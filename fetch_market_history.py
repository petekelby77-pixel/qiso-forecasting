"""Fetch historical (closing) sportsbook totals/spreads for completed games from ESPN summary pickcenter.

Free public endpoint, no key. One request per game; results cached in
data/market_history/<sport>.csv with a SHA-256 of each pickcenter payload for provenance.
Used only for out-of-sample validation of the totals model (never as a model input).
"""
import argparse, hashlib, json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from qiso.feeds import LEAGUES, get_json

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'data/market_history'
COLS = ['event_id', 'provider', 'over_under', 'spread', 'details', 'total_open', 'total_close', 'sha256']


def line(x):
    try:
        return float(str(x).lstrip('ou'))
    except (TypeError, ValueError):
        return None


def one(sport, eid):
    try:
        s = get_json(f'https://site.api.espn.com/apis/site/v2/sports/{LEAGUES[sport]}/summary?event={eid}')
    except Exception:
        return None
    pc = s.get('pickcenter') or []
    if not pc:
        return {'event_id': eid}
    p = pc[0]
    tot = (p.get('total') or {}).get('over') or {}
    raw = json.dumps(pc, sort_keys=True, separators=(',', ':')).encode()
    return {'event_id': eid, 'provider': (p.get('provider') or {}).get('name'), 'over_under': p.get('overUnder'),
            'spread': p.get('spread'), 'details': p.get('details'),
            'total_open': line((tot.get('open') or {}).get('line')), 'total_close': line((tot.get('close') or {}).get('line')),
            'sha256': hashlib.sha256(raw).hexdigest()}


def fetch(sport, since, limit=None, workers=8):
    cache = pd.read_csv(ROOT / f'data/espn_cache/{sport}.csv', dtype={'event_id': str}).dropna(subset=['home_score'])
    cache = cache[pd.to_datetime(cache.date) >= pd.Timestamp(since)]
    path = OUT / f'{sport}.csv'
    done = pd.read_csv(path, dtype={'event_id': str}) if path.exists() else pd.DataFrame(columns=COLS)
    todo = [e for e in cache.event_id if e not in set(done.event_id)]
    if limit:
        todo = todo[-limit:]
    with ThreadPoolExecutor(workers) as pool:
        rows = [r for r in pool.map(lambda e: one(sport, e), todo) if r is not None]
    out = pd.concat([done, pd.DataFrame(rows, columns=COLS)], ignore_index=True).drop_duplicates('event_id', keep='last')
    OUT.mkdir(parents=True, exist_ok=True)
    out.to_csv(path, index=False)
    return {'sport': sport, 'requested': len(todo), 'with_total': int(pd.to_numeric(out.over_under, errors='coerce').notna().sum()), 'rows': len(out)}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--sports', nargs='+', default=['nfl', 'nba', 'cfb', 'nhl', 'cbb'])
    p.add_argument('--since', default='2026-03-01')
    p.add_argument('--limit', type=int)
    a = p.parse_args()
    for s in a.sports:
        print(json.dumps(fetch(s, a.since, a.limit)), flush=True)

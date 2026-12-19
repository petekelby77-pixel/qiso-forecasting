"""Propose Kalshi game-winner contract mappings for today's pregame fixtures (read-only).

Reads Kalshi's public market data (no API key, no account, no orders) and matches open
game-winner markets to ESPN fixtures in the newest daily report by date and team names.
Writes config/contracts.proposed.json with "reviewed": false on every entry, so
daily_qiso.py will NOT quote them until a human checks each mapping, sets reviewed=true,
adds a verified fee, and copies the reviewed entries into config/contracts.json.
Also writes reports/daily/picks/kalshi_asks-<as_of>.csv: the observed YES ask per side,
an informational market reference (no fees, no depth guarantee, not an executable price).
"""
import argparse, json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

import pandas as pd

from qiso.feeds import get_json
from qiso.quotes import KALSHI
from prospective_recorder import latest_report, ROOT

EVENTS = KALSHI.rsplit('/markets', 1)[0] + '/events'
SERIES = {'nfl': 'KXNFLGAME', 'nba': 'KXNBAGAME', 'cfb': 'KXNCAAFGAME', 'nhl': 'KXNHLGAME'}


def open_events(series):
    events, cursor = [], None
    for _ in range(20):
        q = {'series_ticker': series, 'status': 'open', 'with_nested_markets': 'true', 'limit': 200}
        if cursor: q['cursor'] = cursor
        page = get_json(f'{EVENTS}?{urlencode(q)}')
        events += page.get('events', [])
        cursor = page.get('cursor')
        if not cursor: break
    return events


def names_match(kalshi_name, espn_name):
    k, e = (kalshi_name or '').strip().lower(), (espn_name or '').strip().lower()
    # Kalshi disambiguates shared cities with a trailing initial ("New York G", "Los Angeles C").
    return bool(k) and (e == k or e.startswith(k + ' ') or (k[-2:-1] == ' ' and e.startswith(k)))


def propose(report_path):
    r = json.loads(Path(report_path).read_text())
    fx = [f for f in r['forecasts'] if f.get('pregame_verified') and f['sport'] in SERIES]
    proposals, asks, errors = [], [], []
    observed = datetime.now(timezone.utc).isoformat()
    for sport in sorted({f['sport'] for f in fx}):
        try:
            events = open_events(SERIES[sport])
        except Exception as exc:
            errors.append([sport, f'{type(exc).__name__}: {exc}']); continue
        for f in (x for x in fx if x['sport'] == sport):
            day = pd.Timestamp(f['date'])
            tag = f"({day.strftime('%b')} {day.day})"
            hits = []
            for e in events:
                if not e.get('sub_title', '').endswith(tag):
                    continue
                ms = e.get('markets', [])
                home = [m for m in ms if names_match(m.get('yes_sub_title'), f.get('home_name'))]
                away = [m for m in ms if names_match(m.get('yes_sub_title'), f.get('away_name'))]
                if len(home) == 1 and len(away) == 1:
                    hits.append((e, home[0], away[0]))
            if len(hits) != 1:
                continue  # missing or ambiguous: never guess
            e, home, away = hits[0]
            for side, m in (('home_win', home), ('away_win', away)):
                proposals.append({'sport': sport, 'date': f['date'], 'home_team': f['home_team'], 'away_team': f['away_team'],
                                  'event_id': f['event_id'], 'provider': 'kalshi', 'contract_id': m['ticker'], 'side': 'yes',
                                  'selection': side, 'settlement': f'full_game_{side}_draw_loses', 'fee_per_contract': None,
                                  'reviewed': False, 'kalshi_rules': m.get('rules_primary'),
                                  'match_note': f"{e.get('title')} | {m.get('yes_sub_title')} -> {f.get(side.split('_')[0] + '_name')}"})
                asks.append({'sport': sport, 'event_id': f['event_id'], 'selection': side,
                             'team': f.get(side.split('_')[0] + '_name'), 'ticker': m['ticker'],
                             'yes_ask': m.get('yes_ask_dollars'), 'yes_bid': m.get('yes_bid_dollars'),
                             'observed_utc': observed, 'note': 'Kalshi public YES ask; fees excluded; informational only'})
    out = ROOT / 'config/contracts.proposed.json'
    out.write_text(json.dumps(proposals, indent=2))
    picks = Path(report_path).parent / 'picks'; picks.mkdir(exist_ok=True)
    ask_path = picks / f"kalshi_asks-{r['as_of']}.csv"
    pd.DataFrame(asks, columns=['sport', 'event_id', 'selection', 'team', 'ticker', 'yes_ask', 'yes_bid', 'observed_utc', 'note']).to_csv(ask_path, index=False)
    return {'proposals': len(proposals), 'fixtures_considered': len(fx), 'file': str(out), 'asks': str(ask_path), 'errors': errors}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reports', type=Path, default=ROOT / 'reports/daily')
    a = p.parse_args()
    print(json.dumps(propose(latest_report(a.reports)), indent=2))


if __name__ == '__main__':
    main()

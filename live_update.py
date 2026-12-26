"""Pull live public feeds once: ESPN scoreboard odds + game status, ESPN injuries, optional The Odds API.

Outputs (all local):
  data/live/raw/{scoreboard,injuries,oddsapi}/<sport>/*.json  raw envelopes with SHA-256
  data/live/odds_history.csv          every pregame line observation (pruned after 3 days)
  config/sportsbook_snapshot.csv      first + latest observation per line, read by daily_qiso.py
  data/live/market_latest.csv         newest line per game (spread, total, moneyline) for picks
  data/live/live_status.json          pre / in / post state, score and clock per game
  data/live/injuries/<sport>.csv      newest injury report per league
  data/live/feeds_status.json         which feeds worked, coverage counts, errors
"""
import argparse, json, os, time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from qiso.feeds import get_json
from qiso import live_feeds as lf

ROOT = Path(__file__).resolve().parent
LIVE = ROOT / 'data/live'
SNAPSHOT = ROOT / 'config/sportsbook_snapshot.csv'
PT = ZoneInfo('America/Los_Angeles')
BOOK_PRIORITY = ['espn:draftkings', 'espn:espnbet', 'espn:caesars', 'espn:fanduel']


def prune_raw(raw, keep_days={'scoreboard': 1, 'oddsapi': 3, 'injuries': 7}):
    for kind, days in keep_days.items():
        cutoff = time.time() - days * 86400
        for p in (raw / kind).rglob('*.json*'):
            if p.stat().st_mtime < cutoff:
                p.unlink()


def latest_market(history):
    if history.empty:
        return pd.DataFrame()
    h = history.copy()
    h['rank'] = h.provider.map(lambda p: BOOK_PRIORITY.index(p) if p in BOOK_PRIORITY else len(BOOK_PRIORITY))
    h = h.sort_values(['observed_utc'])
    out = []
    for (sport, event), g in h.groupby(['sport', 'event_id']):
        g = g[g['rank'] == g['rank'].min()]
        g = g[g.observed_utc == g.observed_utc.max()]
        r = {'sport': sport, 'event_id': str(event), 'provider': g.provider.iloc[0], 'observed_utc': g.observed_utc.iloc[0],
             'start_utc': g.start_utc.iloc[0]}
        for _, x in g.iterrows():
            if x.market == 'moneyline':
                r[f'ml_{x.selection}'] = int(x.american_odds)
            elif x.market == 'spread':
                r[f'spread_{x.selection}'] = float(x.line); r[f'spread_{x.selection}_odds'] = int(x.american_odds)
            elif x.market == 'total':
                r['total'] = float(x.line); r[f'total_{x.selection}_odds'] = int(x.american_odds)
        out.append(r)
    return pd.DataFrame(out)


def update(sports, days, live=LIVE, snapshot=SNAPSHOT, fetch=get_json):
    raw = live / 'raw'; live.mkdir(parents=True, exist_ok=True)
    observed = datetime.now(timezone.utc)
    today = observed.astimezone(PT).date()
    status = {'observed_utc': observed.isoformat(), 'feeds': {}, 'coverage': {}}
    odds, games = [], []
    for sport in sports:
        feed = status['feeds'].setdefault(sport, {})
        sb_errors, sport_games = [], []
        for offset in range(days):
            day = today + timedelta(days=offset)
            url = lf.scoreboard_url(sport, day)
            try:
                payload = fetch(url); obs = datetime.now(timezone.utc).isoformat()
                lf.save_raw(raw, 'scoreboard', sport, url, payload, obs)
                odds += lf.odds_rows(payload, sport, obs)
                sport_games += lf.status_rows(payload, sport)
            except Exception as exc:
                sb_errors.append(f'{day}: {type(exc).__name__}: {exc}')
        games += sport_games
        feed['espn_scoreboard'] = 'ok' if not sb_errors else ('partial' if sport_games else 'failed')
        if sb_errors: feed['espn_scoreboard_errors'] = sb_errors
        if os.environ.get('THE_ODDS_API_KEY'):
            try:
                pre = [g for g in sport_games if g['state'] == 'pre']
                odds += lf.odds_api_rows(sport, pre, raw, fetch=fetch); feed['the_odds_api'] = 'ok'
            except Exception as exc:
                feed['the_odds_api'] = f'failed: {type(exc).__name__}: {exc}'
        else:
            feed['the_odds_api'] = 'skipped (THE_ODDS_API_KEY not set)'
        if sport in lf.INJURY_SPORTS:
            try:
                _, inj = lf.fetch_injuries(sport, raw, fetch=fetch)
                (live / 'injuries').mkdir(exist_ok=True)
                pd.DataFrame(inj, columns=['sport', 'team_id', 'team', 'player', 'position', 'status', 'out', 'questionable',
                                           'key_position', 'updated', 'note']).to_csv(live / 'injuries' / f'{sport}.csv', index=False)
                feed['espn_injuries'] = f'ok ({len(inj)} players)'
                if sport == 'cfb':
                    # NB-49: ESPN's CFB injury endpoint only returns leftover 2020-2022 rows. When the
                    # newest ESPN CFB report is stale, refresh the KOOGA bowl opt-out tracker fallback.
                    try:
                        upd = pd.to_datetime(pd.Series([r.get('updated') for r in inj]), utc=True, errors='coerce')
                        newest = upd.max()
                        stale = pd.isna(newest) or (pd.Timestamp.now(tz='UTC') - newest).days > 21
                    except Exception:
                        stale = True
                    if stale:
                        try:
                            from qiso import cfb_availability as CFB
                            kdf, knote = CFB.refresh_kooga(live / 'injuries')
                            feed['cfb_kooga_fallback'] = (f'ok ({len(kdf)} players, tracker {CFB.feed_date(kdf)})'
                                                          if kdf is not None else knote)
                        except Exception as exc:
                            feed['cfb_kooga_fallback'] = f'failed: {type(exc).__name__}: {exc}'
                    else:
                        feed['espn_injuries'] += ' (current)'
            except Exception as exc:
                feed['espn_injuries'] = f'failed: {type(exc).__name__}: {exc}'
                if sport == 'cfb':
                    try:
                        from qiso import cfb_availability as CFB
                        kdf, knote = CFB.refresh_kooga(live / 'injuries')
                        feed['cfb_kooga_fallback'] = (f'ok ({len(kdf)} players, tracker {CFB.feed_date(kdf)})'
                                                      if kdf is not None else knote)
                    except Exception as exc2:
                        feed['cfb_kooga_fallback'] = f'failed: {type(exc2).__name__}: {exc2}'
        else:
            feed['espn_injuries'] = 'not published by ESPN for this league'
    # odds history -> snapshot
    hist_path = live / 'odds_history.csv'
    new = pd.DataFrame(odds, columns=lf.ODDS_COLUMNS)
    hist = pd.concat([pd.read_csv(hist_path, dtype={'event_id': str, 'line': str}) if hist_path.exists() else None, new.astype({'line': str})],
                     ignore_index=True)
    if not hist.empty:
        hist['line'] = hist.line.fillna('').replace({'nan': ''})
        hist = hist.drop_duplicates(['provider', 'sport', 'event_id', 'market', 'selection', 'line', 'observed_utc'])
        keep = pd.to_datetime(hist.start_utc, utc=True) > pd.Timestamp(observed) - pd.Timedelta(days=3)
        hist = hist[keep]
    hist.to_csv(hist_path, index=False)
    key = ['provider', 'sport', 'event_id', 'market', 'selection', 'line']
    snap = pd.concat([hist.sort_values('observed_utc').groupby(key, dropna=False).head(1),
                      hist.sort_values('observed_utc').groupby(key, dropna=False).tail(1)]).drop_duplicates()
    snapshot.parent.mkdir(parents=True, exist_ok=True)
    snap[lf.ODDS_COLUMNS].to_csv(snapshot, index=False)
    market = latest_market(hist)
    market.to_csv(live / 'market_latest.csv', index=False)
    (live / 'live_status.json').write_text(json.dumps({'observed_utc': observed.isoformat(), 'games': games}, indent=1))
    for sport in sports:
        g = [x for x in games if x['sport'] == sport]
        m = market[market.sport.eq(sport)] if not market.empty else market
        status['coverage'][sport] = {
            'games': len(g), 'pregame': sum(x['state'] == 'pre' for x in g), 'in_progress': sum(x['state'] == 'in' for x in g),
            'final': sum(x['state'] == 'post' for x in g),
            'with_moneyline': int(m.filter(like='ml_home').notna().any(axis=1).sum()) if len(m) else 0,
            'with_spread': int(m['spread_home'].notna().sum()) if len(m) and 'spread_home' in m else 0,
            'with_total': int(m['total'].notna().sum()) if len(m) and 'total' in m else 0}
    status['odds_rows_this_pull'] = len(odds)
    prune_raw(raw)
    (live / 'feeds_status.json').write_text(json.dumps(status, indent=2))
    return status


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--sports', nargs='+', default=['nfl', 'nba', 'cfb', 'cbb', 'nhl', 'soccer'])
    p.add_argument('--days', type=int, default=2)
    a = p.parse_args()
    print(json.dumps(update(a.sports, a.days), indent=2))


if __name__ == '__main__':
    main()

"""Totals v2 projections for the fixtures in the newest daily report (+ documented injury adjustment).

Writes data/live/totals_v2.csv: event_id, sport, v2 home/away points, v2 total (rest-adjusted),
injury adjustment and its reasons, residual sd. Parameters come from data/models/totals_v2.json
(chosen on training data by validate_totals.py). Injury adjustment (live only, unvalidated):
  NFL/CFB: starting-calibre QB listed Out or Doubtful (not season-long IR) -> team -2.5 pts
  NBA: player in the league top-40 points per game listed Out -> team -2.0 pts (max 2 per team)
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from daily_qiso import dataset
from prospective_recorder import latest_report, ROOT
from qiso import totals_model as tm
from qiso import live_feeds as lf
from qiso.feeds import get_json

LIVE = ROOT / 'data/live'
STARS_URL = 'https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/statistics/byathlete?limit=40&sort=offensive.avgPoints:desc'


def nba_stars(fetch=get_json, raw=LIVE / 'raw'):
    """{normalized name: ppg} for the league's top-40 scorers (ESPN public stats)."""
    payload = fetch(STARS_URL)
    lf.save_raw(raw, 'stats', 'nba', STARS_URL, payload, datetime.now(timezone.utc).isoformat())
    cats = {c['name']: c for c in payload.get('categories', [])}
    names = cats.get('offensive', {}).get('names', [])
    i = names.index('avgPoints') if 'avgPoints' in names else None
    out = {}
    for a in payload.get('athletes', []):
        ppg = None
        for c in a.get('categories', []):
            if c.get('name') == 'offensive' and i is not None:
                ppg = c['values'][i]
        out[lf.norm(a['athlete'].get('displayName'))] = ppg
    return out


def injury_adjustments(sport, injuries, stars=None):
    """{team_id: (points, [reasons])} from the newest ESPN injury CSV rows."""
    adj = {}
    if injuries is None or injuries.empty or sport not in tm.INJURY_POINTS:
        return adj
    recent = pd.to_datetime(injuries.updated, utc=True, errors='coerce') > pd.Timestamp.now(tz='UTC') - pd.Timedelta(days=30)
    for r in injuries[recent].to_dict('records'):
        status = str(r['status']).lower()
        team = str(r['team_id'])
        if sport in ('nfl', 'cfb') and r['position'] == 'QB' and status in ('out', 'doubtful'):
            pts, why = tm.INJURY_POINTS[sport]['QB'], f"QB {r['player']} {r['status']}"
        elif sport == 'nba' and stars and status == 'out' and lf.norm(r['player']) in stars:
            pts, why = tm.INJURY_POINTS['nba']['STAR'], f"star {r['player']} ({stars[lf.norm(r['player'])]:.1f} ppg) Out"
        else:
            continue
        cur = adj.setdefault(team, [0.0, []])
        if sport == 'nba' and len(cur[1]) >= tm.INJURY_CAP['nba']:
            continue
        if sport in ('nfl', 'cfb') and cur[1]:
            continue  # one QB adjustment per team
        cur[0] -= pts; cur[1].append(why)
    return adj


def forecast(report_path, history_dir=ROOT / 'data/espn_cache', models=ROOT / 'data/models/totals_v2.json', live=LIVE, fetch=get_json):
    cfg = json.loads(Path(models).read_text())
    r = json.loads(Path(report_path).read_text())
    fx = pd.DataFrame(r['forecasts'])
    rows = []
    for sport, group in fx.groupby('sport'):
        m = cfg['sports'].get(sport)
        if not m:
            continue
        hist = dataset(Path(history_dir) / f'{sport}.csv', sport)
        hist = hist[hist.date < pd.Timestamp(r['as_of'])].dropna(subset=['home_score', 'away_score'])
        cache = pd.read_csv(Path(history_dir) / f'{sport}.csv', dtype={'event_id': str})
        neutral = dict(zip(cache.event_id, cache.neutral_site))
        f = group[['event_id', 'date', 'home_team', 'away_team']].assign(
            sport=sport, home_score=float('nan'), away_score=float('nan'),
            neutral_site=[neutral.get(str(e), False) for e in group.event_id])
        games = pd.concat([hist, f], ignore_index=True)
        p = tm.ratings(games, m['params']['eta'], m['params']['lam'], mu_rate=m['params'].get('mu_rate', 0.01))
        g = games.join(p).iloc[len(hist):]
        rest = tm.apply_rest(g, m['rest_beta'])
        inj_path = Path(live) / 'injuries' / f'{sport}.csv'
        injuries = pd.read_csv(inj_path, dtype={'team_id': str}) if inj_path.exists() else None
        stars = None
        if sport == 'nba':
            try: stars = nba_stars(fetch, Path(live) / 'raw')
            except Exception: stars = None
        adj = injury_adjustments(sport, injuries, stars)
        for (_, x), rest_adj in zip(g.iterrows(), rest):
            ah, aa = adj.get(str(x.home_team), [0.0, []]), adj.get(str(x.away_team), [0.0, []])
            hp, ap = x.pred_home + rest_adj / 2 + ah[0], x.pred_away + rest_adj / 2 + aa[0]
            rows.append({'sport': sport, 'event_id': str(x.event_id), 'v2_home': round(hp, 2), 'v2_away': round(ap, 2),
                         'v2_total': round(hp + ap, 2), 'v2_total_no_injury': round(x.pred_home + x.pred_away + rest_adj, 2),
                         'injury_total_adj': ah[0] + aa[0], 'injury_adj_reasons': ' | '.join(ah[1] + aa[1]),
                         'residual_sd': m['residual_sd'], 'use_v2': m['use_v2']})
    out = Path(live) / 'totals_v2.csv'
    pd.DataFrame(rows).to_csv(out, index=False)
    return {'file': str(out), 'rows': len(rows), 'version': cfg['version']}


if __name__ == '__main__':
    print(json.dumps(forecast(latest_report(ROOT / 'reports/daily'))))

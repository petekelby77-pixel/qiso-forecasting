"""Strict live scoreboard normalization; experimental conditional win estimates.
No calibration or market-edge claim is made by this module.
"""
from datetime import datetime, timezone
from math import isfinite, sqrt
from statistics import NormalDist
import re

RULES = {'nba': (4, 720), 'cbb': (2, 1200), 'nfl': (4, 900), 'nhl': (3, 1200)}

def estimate(sport, home_score, away_score, period, clock, pregame_home, margin_sd):
    """Normal remaining-margin approximation, regulation only; no overtime estimate."""
    if sport not in RULES:
        raise ValueError('Unsupported league')
    periods, seconds = RULES[sport]
    if not isinstance(period, int) or not 1 <= period <= periods:
        raise ValueError('Unsupported period or overtime')
    match = re.fullmatch(r'(\d+):([0-5]\d)', str(clock))
    if not match:
        raise ValueError('Invalid game clock')
    left = int(match[1])*60 + int(match[2])
    if left > seconds:
        raise ValueError('Clock exceeds period length')
    if any(not isfinite(x) or x < 0 or x != int(x) for x in (home_score, away_score)):
        raise ValueError('Invalid score')
    if not 0 < pregame_home < 1 or not isfinite(margin_sd) or margin_sd <= 0:
        raise ValueError('Invalid pregame probability or margin uncertainty')
    fraction = ((periods-period)*seconds+left)/(periods*seconds)
    if fraction <= 0:
        raise ValueError('Regulation ended; require official result or overtime model')
    mean = home_score-away_score + NormalDist().inv_cdf(pregame_home)*margin_sd*fraction
    p = NormalDist().cdf(mean/(margin_sd*sqrt(fraction)))
    return {'p_home_approx': p, 'p_away_approx': 1-p, 'remaining_fraction': fraction,
            'calibrated': False, 'research_flag': False,
            'limitations': 'Binary approximation; excludes ties, overtime, possession, lineups and live calibration'}

def live_rows(payload, sport, observed_at):
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError('Observation timestamp requires timezone')
    rows=[]
    for event in payload['events']:
        competition, = event['competitions']
        status = competition.get('status', event.get('status', {}))
        if status.get('type', {}).get('state') != 'in':
            continue
        teams = {t['homeAway']: t for t in competition['competitors']}
        h,a=teams['home'],teams['away']
        if not all(str(t['team'].get('id','')).isdigit() for t in (h,a)):
            continue
        rows.append({'sport':sport,'event_id':str(event['id']), 'home_team':str(h['team']['id']),
                     'away_team':str(a['team']['id']), 'home_score':int(h['score']), 'away_score':int(a['score']),
                     'period':status.get('period'), 'clock':status.get('displayClock'),
                     'observed_at_utc':observed_at.astimezone(timezone.utc).isoformat(),
                     'source':'espn', 'source_timestamp_verified':False})
    return rows

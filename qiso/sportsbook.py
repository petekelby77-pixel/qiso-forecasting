"""Read-only sportsbook observations (manual or public-feed); never executable quotes.

Providers: 'getdown247' (manual entry), 'espn:<book>' (ESPN public scoreboard odds, e.g.
espn:draftkings) and 'oddsapi:<book>' (The Odds API, only when THE_ODDS_API_KEY is set).
"""
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation


def load_snapshot(path, now=None):
    now = now or datetime.now(timezone.utc)
    rows = []
    seen = set()
    with open(path, newline='', encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            provider = row['provider']
            if provider != 'getdown247' and not (provider.startswith(('espn:', 'oddsapi:')) and len(provider.split(':', 1)[1]) > 0):
                raise ValueError('Unsupported provider')
            observed = datetime.fromisoformat(row['observed_utc'])
            start = datetime.fromisoformat(row['start_utc'])
            if observed.tzinfo is None or start.tzinfo is None or not observed <= now or observed >= start:
                raise ValueError('Invalid pregame timestamp')
            sports = {'nfl','nba','nhl','cbb'} if provider == 'getdown247' else {'nfl','nba','nhl','cbb','cfb','soccer'}
            if row['sport'] not in sports or not row['event_id'].strip():
                raise ValueError('Invalid event identity')
            market, selection = row['market'], row['selection']
            moneyline = {'home','away','draw'} if row['sport'] == 'soccer' else {'home','away'}
            if selection not in {'moneyline': moneyline, 'spread': {'home','away'}, 'total': {'over','under'}}.get(market,set()):
                raise ValueError('Invalid market selection')
            try:
                odds = Decimal(row['american_odds'])
                line = Decimal(row['line']) if market != 'moneyline' else None
                if not odds.is_finite() or odds != odds.to_integral_value() or abs(odds) < 100:
                    raise ValueError('Invalid American odds')
                if line is not None and (not line.is_finite() or line*2 != (line*2).to_integral_value()):
                    raise ValueError('Invalid line')
                if market == 'moneyline' and row['line'].strip():
                    raise ValueError('Moneyline must not have a line')
            except InvalidOperation as exc:
                raise ValueError('Invalid numeric input') from exc
            key = (row['sport'],row['event_id'],market,selection,line,observed)
            if key in seen: raise ValueError('Duplicate observation')
            seen.add(key)
            implied = 100/(odds+100) if odds>0 else -odds/(-odds+100)
            rows.append(dict(row, implied_probability=float(implied), research_flag=False,
                             status='manual_unverified' if provider == 'getdown247' else 'feed_unverified', executable=False,
                             age_seconds=(now-observed).total_seconds()))
    return rows


def paired_benchmarks(rows):
    """Normalize exact simultaneous two-sided half-point markets, for research only.

    NFL moneylines and integer lines are excluded because push/tie rules are unknown.
    No cross-provider or cross-timestamp pairing is permitted.
    """
    groups = {}
    for row in rows:
        market = row['market']
        if market == 'moneyline':
            if row['sport'] == 'nfl':
                continue
            line = None
        else:
            line = Decimal(row['line'])
            if line % 1 == 0 or (market == 'total' and line <= 0):
                continue
            if market == 'spread' and row['selection'] == 'away':
                line = -line
        key = (row['provider'], row['sport'], row['event_id'], market, line,
               datetime.fromisoformat(row['observed_utc']), datetime.fromisoformat(row['start_utc']))
        groups.setdefault(key, []).append(row)
    result = []
    for key, pair in groups.items():
        expected = {'over', 'under'} if key[3] == 'total' else {'home', 'away'}
        if len(pair) != 2 or {r['selection'] for r in pair} != expected:
            continue
        total = sum(r['implied_probability'] for r in pair)
        result.append(dict(provider=key[0], sport=key[1], event_id=key[2], market=key[3],
                           canonical_line=None if key[4] is None else float(key[4]),
                           observed_utc=key[5].isoformat(), start_utc=key[6].isoformat(),
                           overround=total-1, normalized_probabilities={r['selection']:r['implied_probability']/total for r in pair},
                           status='manual_unverified', executable=False, research_flag=False))
    return result

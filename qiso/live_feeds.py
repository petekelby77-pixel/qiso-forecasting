"""Free public live feeds: ESPN scoreboard odds + game status, ESPN injuries, optional The Odds API.

Every network payload is stored as a raw envelope {url, observed_at, sha256, payload} so the
derived rows can be re-verified later. Nothing here places, posts or authenticates anything.
"""
import gzip, hashlib, json, os, re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

from .feeds import LEAGUES, get_json

ESPN = 'https://site.api.espn.com/apis/site/v2/sports'
ODDS_API = 'https://api.the-odds-api.com/v4/sports'
ODDS_API_KEYS = {'nfl': 'americanfootball_nfl', 'nba': 'basketball_nba', 'cfb': 'americanfootball_ncaaf',
                 'cbb': 'basketball_ncaab', 'nhl': 'icehockey_nhl', 'soccer': 'soccer_epl'}
ODDS_COLUMNS = ['provider', 'sport', 'event_id', 'market', 'selection', 'line', 'american_odds', 'observed_utc', 'start_utc']
INJURY_SPORTS = {'nfl', 'nba', 'nhl', 'cfb'}  # ESPN publishes no league injury feed for cbb / EPL
OUT = {'out', 'injured reserve', 'doubtful', 'suspension', 'suspended', 'day-to-day out', 'physically unable to perform'}
KEY_POSITIONS = {'nfl': {'QB'}, 'cfb': {'QB'}, 'nhl': {'G'}, 'nba': set()}


def now_utc():
    return datetime.now(timezone.utc)


def save_raw(directory, kind, sport, url, payload, observed):
    """Write a gzip envelope; an unchanged payload (same SHA-256 as the newest file) is not re-saved."""
    raw = json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()
    digest = hashlib.sha256(raw).hexdigest()
    folder = Path(directory) / kind / sport
    folder.mkdir(parents=True, exist_ok=True)
    marker = folder / f'.last-{hashlib.sha1(url.encode()).hexdigest()[:10]}'
    if marker.exists() and marker.read_text() == digest:
        return None
    path = folder / f"{observed.replace(':', '-')}_{digest[:12]}.json.gz"
    with gzip.open(path, 'wt', encoding='utf-8') as f:
        json.dump({'kind': kind, 'sport': sport, 'url': url, 'observed_at': observed, 'sha256': digest, 'payload': payload}, f)
    marker.write_text(digest)
    return path


def verify_raw(path):
    opener = gzip.open if str(path).endswith('.gz') else open
    with opener(path, 'rt', encoding='utf-8') as f:
        e = json.load(f)
    raw = json.dumps(e['payload'], sort_keys=True, separators=(',', ':')).encode()
    if hashlib.sha256(raw).hexdigest() != e['sha256']:
        raise ValueError('payload digest mismatch')
    return e


def scoreboard_url(sport, day):
    q = {'dates': day.strftime('%Y%m%d'), 'limit': 500}
    if sport in {'cbb', 'cfb'}:
        q['groups'] = 50 if sport == 'cbb' else 90
    return f'{ESPN}/{LEAGUES[sport]}/scoreboard?{urlencode(q)}'


def american(value):
    if value is None:
        return None
    s = str(value).strip().upper()
    if s in {'EVEN', 'EV'}:
        return 100
    try:
        v = int(float(s.replace('+', '')))
    except ValueError:
        return None
    return v if abs(v) >= 100 else None


def number(value):
    if value is None:
        return None
    s = str(value).strip().lower().lstrip('ou')
    if s in {'pk', 'pick', 'even'}:
        return 0.0
    try:
        v = float(s)
    except ValueError:
        return None
    return v if (v * 2).is_integer() else None


def _side(block, key):
    side = (block or {}).get(key) or {}
    return side.get('close') or side.get('current') or side.get('open') or {}


def odds_rows(payload, sport, observed):
    """Pregame sportsbook rows (qiso.sportsbook format) from an ESPN scoreboard payload."""
    rows = []
    t_obs = datetime.fromisoformat(observed)
    for event in payload.get('events', []):
        comps = event.get('competitions') if isinstance(event, dict) else None
        if not isinstance(comps, list) or len(comps) != 1 or 'id' not in event:
            continue
        c = comps[0]
        state = ((c.get('status') or event.get('status') or {}).get('type') or {}).get('state')
        start = c.get('date')
        if state != 'pre' or not start:
            continue
        start_iso = datetime.fromisoformat(start.replace('Z', '+00:00')).isoformat()
        if datetime.fromisoformat(start_iso) <= t_obs:
            continue
        for o in c.get('odds') or []:
            book = re.sub(r'[^a-z0-9]+', '', ((o.get('provider') or {}).get('name') or 'unknown').lower()) or 'unknown'
            provider = f'espn:{book}'
            base = dict(provider=provider, sport=sport, event_id=str(event['id']), observed_utc=observed, start_utc=start_iso)
            ml = o.get('moneyline') or {}
            for sel in ('home', 'away') + (('draw',) if sport == 'soccer' else ()):
                odds = american(_side(ml, sel).get('odds'))
                if odds is None and sel == 'draw':
                    odds = american((o.get('drawOdds') or {}).get('moneyLine'))
                if odds is not None:
                    rows.append(dict(base, market='moneyline', selection=sel, line='', american_odds=odds))
            ps = o.get('pointSpread') or {}
            for sel in ('home', 'away'):
                q = _side(ps, sel); line, odds = number(q.get('line')), american(q.get('odds'))
                if line is not None and odds is not None:
                    rows.append(dict(base, market='spread', selection=sel, line=line, american_odds=odds))
            tot = o.get('total') or {}
            for sel in ('over', 'under'):
                q = _side(tot, sel); line, odds = number(q.get('line')), american(q.get('odds'))
                if line is None and o.get('overUnder') is not None:
                    line = number(o.get('overUnder'))
                if line is not None and line > 0 and odds is not None:
                    rows.append(dict(base, market='total', selection=sel, line=line, american_odds=odds))
    return rows


def status_rows(payload, sport):
    """Game state for the live board: pre / in / post with score and clock."""
    out = []
    for event in payload.get('events', []):
        comps = event.get('competitions') if isinstance(event, dict) else None
        if not isinstance(comps, list) or len(comps) != 1 or 'id' not in event:
            continue
        c = comps[0]
        st = (c.get('status') or event.get('status') or {})
        typ = st.get('type') or {}
        teams = {t.get('homeAway'): t for t in c.get('competitors', [])}
        h, a = teams.get('home', {}), teams.get('away', {})
        out.append({'sport': sport, 'event_id': str(event['id']), 'start_utc': c.get('date'),
                    'state': typ.get('state'), 'status': typ.get('name'), 'detail': typ.get('shortDetail') or typ.get('detail'),
                    'completed': bool(typ.get('completed')),
                    'home_team': str((h.get('team') or {}).get('id')), 'away_team': str((a.get('team') or {}).get('id')),
                    'home_name': (h.get('team') or {}).get('displayName'), 'away_name': (a.get('team') or {}).get('displayName'),
                    'home_score': h.get('score'), 'away_score': a.get('score')})
    return out


def injury_rows(payload, sport):
    rows = []
    for team in payload.get('injuries', []):
        for i in team.get('injuries', []):
            a = i.get('athlete') or {}
            pos = ((a.get('position') or {}).get('abbreviation') or '').upper()
            status = (i.get('status') or (i.get('type') or {}).get('description') or '').strip()
            low = status.lower()
            rows.append({'sport': sport, 'team_id': str(team.get('id')), 'team': team.get('displayName'),
                         'player': a.get('displayName'), 'position': pos, 'status': status,
                         'out': low in OUT or low.startswith('out'), 'questionable': low.startswith('questionable'),
                         'key_position': pos in KEY_POSITIONS.get(sport, set()),
                         'updated': i.get('date'), 'note': i.get('shortComment')})
    return rows


def fetch_injuries(sport, raw_dir, fetch=get_json):
    if sport not in INJURY_SPORTS:
        return None, []
    url = f'{ESPN}/{LEAGUES[sport]}/injuries'
    observed = now_utc().isoformat()
    payload = fetch(url)
    path = save_raw(raw_dir, 'injuries', sport, url, payload, observed)
    return path, injury_rows(payload, sport)


def norm(name):
    return re.sub(r'[^a-z0-9]', '', (name or '').lower())


def odds_api_rows(sport, fixtures, raw_dir, key=None, fetch=get_json):
    """Optional: The Odds API (needs THE_ODDS_API_KEY). Matches events to ESPN fixtures by full team names."""
    key = key or os.environ.get('THE_ODDS_API_KEY')
    if not key or sport not in ODDS_API_KEYS:
        return []
    url = f"{ODDS_API}/{ODDS_API_KEYS[sport]}/odds?" + urlencode({'apiKey': key, 'regions': 'us', 'markets': 'h2h,spreads,totals', 'oddsFormat': 'american'})
    observed = now_utc().isoformat()
    payload = fetch(url)
    save_raw(raw_dir, 'oddsapi', sport, url.replace(key, 'REDACTED'), payload, observed)
    index = {(norm(f['home_name']), norm(f['away_name'])): f for f in fixtures}
    rows = []
    for ev in payload if isinstance(payload, list) else []:
        f = index.get((norm(ev.get('home_team')), norm(ev.get('away_team'))))
        if not f:
            continue
        start = datetime.fromisoformat(ev['commence_time'].replace('Z', '+00:00'))
        if start <= datetime.fromisoformat(observed):
            continue
        for b in ev.get('bookmakers', []):
            base = dict(provider=f"oddsapi:{norm(b.get('key'))}", sport=sport, event_id=str(f['event_id']),
                        observed_utc=observed, start_utc=start.isoformat())
            for m in b.get('markets', []):
                for o in m.get('outcomes', []):
                    price = american(o.get('price'))
                    if price is None:
                        continue
                    if m['key'] == 'h2h':
                        sel = 'home' if o['name'] == ev['home_team'] else 'away' if o['name'] == ev['away_team'] else 'draw'
                        rows.append(dict(base, market='moneyline', selection=sel, line='', american_odds=price))
                    elif m['key'] == 'spreads' and number(o.get('point')) is not None:
                        sel = 'home' if o['name'] == ev['home_team'] else 'away'
                        rows.append(dict(base, market='spread', selection=sel, line=number(o['point']), american_odds=price))
                    elif m['key'] == 'totals' and number(o.get('point')) is not None:
                        rows.append(dict(base, market='total', selection=o['name'].lower(), line=number(o['point']), american_odds=price))
    return rows

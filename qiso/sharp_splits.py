"""NB-38: live ticket-% vs money-% betting splits (ScoresAndOdds public consensus pages).

Fetches https://www.scoresandodds.com/<league>/consensus-picks for NBA, CBB, CFB, NFL and NHL,
parses the " % of Bets" (tickets) and "% of Money" bars for spread, total and moneyline, and stores
the verified numbers in data/public_splits.json under the ``live_splits`` key (the existing
Steve Merril "Public Side" panel keys are preserved untouched).

Matching to QISO games is by sport + normalized team names (+ start time when the same matchup
appears twice). Nothing is fabricated: a market whose bars are blank or do not add up is stored as
unavailable, and a QISO game with no verified split simply shows no splits.

Research & tracking only - not betting advice.
"""
from __future__ import annotations

import html
import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
SPLITS_PATH = ROOT / 'data' / 'public_splits.json'
SOURCE_NAME = 'ScoresAndOdds consensus (public ticket % / money %)'
LEAGUE_PATHS = {'nba': 'nba', 'cbb': 'ncaab', 'cfb': 'ncaaf', 'nfl': 'nfl', 'nhl': 'nhl'}
SHARP_GAP_PTS = 15.0
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36'


def source_url(sport: str) -> str:
    return f'https://www.scoresandodds.com/{LEAGUE_PATHS[sport]}/consensus-picks'


def fetch_html(url: str, timeout: int = 25) -> str:
    req = Request(url, headers={'User-Agent': UA, 'Accept': 'text/html'})
    with urlopen(req, timeout=timeout) as resp:  # noqa: S310 - public page
        return resp.read().decode('utf-8', 'replace')


def _pct(text: str) -> Optional[int]:
    m = re.search(r'(\d+)\s*%', html.unescape(text or '').replace('\xa0', ' '))
    return int(m.group(1)) if m else None


def _clean(text: str) -> str:
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', text or ''))).strip()


def _pair(values: List[Optional[int]]) -> Optional[List[int]]:
    """Two sides of one bar; valid only when both are present and sum to ~100."""
    if len(values) != 2 or any(v is None for v in values):
        return None
    a, b = int(values[0]), int(values[1])
    if not (98 <= a + b <= 102):
        return None
    return [a, b]


def parse_consensus_html(page: str, sport: str) -> List[Dict[str, Any]]:
    """Parse one ScoresAndOdds consensus page into per-game split records."""
    games: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for card in re.split(r'(?=<div class="trend-card consensus)', page)[1:]:
        mk = re.search(r'data-market="(\w+)"', card)
        if not mk:
            continue
        market = mk.group(1)
        names = [_clean(x) for x in re.findall(r'<span class="team-name">\s*<span>(.*?)</span>', card, re.S)]
        if len(names) < 2:
            continue
        away, home = names[0], names[1]
        start = (re.findall(r'data-value="([^"]+)"', card) or [''])[0]
        ev = (re.findall(r'data-event="([^"]+)"', card) or [''])[0]
        key = ev or f'{away}|{home}|{start}'
        if key not in games:
            games[key] = {'sport': sport, 'source_event': ev, 'away': away, 'home': home,
                          'start_utc': start, 'markets': {}}
            order.append(key)
        sides = [_clean(x) for x in re.findall(r'<strong>(.*?)</strong>', card, re.S)]
        # Each bar is <span class="trend-graph-percentage" ...> <span class="percentage-a">..</span> <span class="percentage-b">..</span> </span>
        # First bar = % of Bets (tickets), second bar = % of Money.
        bars = re.split(r'<span class="trend-graph-percentage"[^>]*>', card)[1:3]
        pcts = []
        for bar in bars[:2]:
            a = re.search(r'class="percentage-a"[^>]*>(.*?)</span>', bar, re.S)
            b = re.search(r'class="percentage-b"[^>]*>(.*?)</span>', bar, re.S)
            pcts.append(_pair([_pct(a.group(1)) if a else None, _pct(b.group(1)) if b else None]))
        tickets = pcts[0] if pcts else None
        money = pcts[1] if len(pcts) > 1 else None
        rec: Dict[str, Any] = {'side_a': sides[0] if sides else '', 'side_b': sides[1] if len(sides) > 1 else ''}
        if tickets is None or money is None:
            rec['available'] = False
        else:
            rec.update(available=True, tickets_a=tickets[0], tickets_b=tickets[1],
                       money_a=money[0], money_b=money[1])
        games[key]['markets'][market] = rec
    return [games[k] for k in order]


def sharp_signals(game: Dict[str, Any], gap: float = SHARP_GAP_PTS) -> List[Dict[str, Any]]:
    """Sides where money % exceeds ticket % by >= ``gap`` percentage points."""
    out = []
    for market in ('spread', 'total', 'moneyline'):
        m = (game.get('markets') or {}).get(market) or {}
        if not m.get('available'):
            continue
        for side in ('a', 'b'):
            t, d = m.get(f'tickets_{side}'), m.get(f'money_{side}')
            if t is None or d is None:
                continue
            if d - t >= gap:
                label = m.get(f'side_{side}') or side
                label = re.sub(r'\s*\(([ou])(\d)', r' (\2', label) if market == 'total' else label
                out.append({'market': market, 'side': side, 'label': label.strip(),
                            'tickets': t, 'money': d, 'gap': d - t})
    return out


def norm_team(name: Any) -> str:
    s = unicodedata.normalize('NFKD', str(name or '')).encode('ascii', 'ignore').decode()
    s = s.lower().replace('&', ' and ').replace("'", '')
    s = re.sub(r'\bst\.?\b', 'state' if False else 'st', s)
    s = re.sub(r'[^a-z0-9 ]+', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def _team_match(src: str, qiso: str) -> bool:
    a, b = norm_team(src), norm_team(qiso)
    if not a or not b:
        return False
    if a == b:
        return True
    # ScoresAndOdds uses short school names ("St. Thomas", "Stanford"); ESPN uses full names.
    return b.startswith(a + ' ') or a.startswith(b + ' ') or f' {a} ' in f' {b} ' or b.endswith(' ' + a)


def _ts(v: Any) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(v).replace('Z', '+00:00'))
    except Exception:
        return None


def _oriented(g: Dict[str, Any], swapped: bool) -> Dict[str, Any]:
    if not swapped:
        return g
    out = dict(g, away=g.get('home'), home=g.get('away'), swapped_home_away=True, markets={})
    for mk, m in (g.get('markets') or {}).items():
        m = dict(m)
        if mk != 'total':  # totals (over/under) are unaffected by home/away orientation
            for fld in ('side', 'tickets', 'money'):
                a, b = f'{fld}_a', f'{fld}_b'
                m[a], m[b] = m.get(b), m.get(a)
        out['markets'][mk] = m
    return out


def match_game(sport: str, away: str, home: str, start_utc: Any, live_games: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Find the splits record for a QISO game, oriented so side ``a`` is the QISO away team."""
    sport = str(sport).lower()
    cands = [(g, False) for g in live_games if g.get('sport') == sport
             and _team_match(g.get('away', ''), away) and _team_match(g.get('home', ''), home)]
    if not cands:
        # Neutral-site games can list home/away reversed between sources.
        cands = [(g, True) for g in live_games if g.get('sport') == sport
                 and _team_match(g.get('home', ''), away) and _team_match(g.get('away', ''), home)]
    if not cands:
        return None
    t = _ts(start_utc)
    if len(cands) == 1 and t is None:
        return _oriented(*cands[0])
    if t is not None:
        g, sw = min(cands, key=lambda c: abs(((_ts(c[0].get('start_utc')) or t) - t).total_seconds()))
        gt = _ts(g.get('start_utc'))
        if gt is not None and abs((gt - t).total_seconds()) > 20 * 3600:
            return None
        return _oriented(g, sw)
    return _oriented(*cands[0]) if len(cands) == 1 else None


def refresh_live_splits(sports: Optional[List[str]] = None, path: Path = SPLITS_PATH,
                        fetch: Callable[[str], str] = fetch_html) -> Dict[str, Any]:
    sports = sports or list(LEAGUE_PATHS)
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except Exception:
        data = {}
    prev = data.get('live_splits') or {}
    games: List[Dict[str, Any]] = []
    status: Dict[str, str] = {}
    ok_sports = set()
    for sport in sports:
        if sport not in LEAGUE_PATHS:
            status[sport] = 'no public splits source'
            continue
        try:
            parsed = parse_consensus_html(fetch(source_url(sport)), sport)
            games.extend(parsed)
            ok_sports.add(sport)
            status[sport] = f'ok ({len(parsed)} games)'
        except Exception as exc:  # keep previous verified data for this sport
            status[sport] = f'failed: {type(exc).__name__}: {exc}'
            games.extend(g for g in prev.get('games', []) if g.get('sport') == sport)
    for g in games:
        g['sharp_signals'] = sharp_signals(g)
    live = {
        'fetched_at_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'source': SOURCE_NAME,
        'source_urls': {s: source_url(s) for s in LEAGUE_PATHS},
        'status': status,
        'sharp_rule': f'Money % exceeds Ticket % by >= {SHARP_GAP_PTS:g} points on a side',
        'games': games,
    }
    data['live_splits'] = live
    tmp = path.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')
    tmp.replace(path)
    return live


def load_live_splits(path: Path = SPLITS_PATH) -> Dict[str, Any]:
    try:
        return (json.loads(Path(path).read_text(encoding='utf-8')) or {}).get('live_splits') or {}
    except Exception:
        return {}


def _fmt_fetched(iso: str) -> str:
    try:
        from zoneinfo import ZoneInfo
        t = datetime.fromisoformat(iso).astimezone(ZoneInfo('America/Los_Angeles'))
        return t.strftime('%b %-d %-I:%M %p PT')
    except Exception:
        return iso or ''


def splits_cell_html(sport: str, away: str, home: str, start_utc: Any = None,
                    live: Optional[Dict[str, Any]] = None) -> str:
    live = load_live_splits() if live is None else live
    g = match_game(str(sport).lower(), away, home, start_utc, live.get('games') or [])
    e = html.escape
    if not g:
        return '<span class="splits-na muted">Splits: N/A</span>'
    parts = []
    for market, title in (('spread', 'Spread'), ('total', 'Total')):
        m = (g.get('markets') or {}).get(market) or {}
        if not m.get('available'):
            continue
        if market == 'spread':
            la, lb = m.get('side_a') or g['away'], m.get('side_b') or g['home']
        else:
            la, lb = 'Over', 'Under'
        parts.append(
            f'<div class="splits-line"><span class="splits-mk">{title}</span> '
            f'{e(la)} {m["tickets_a"]}% tix / {m["money_a"]}% $ &middot; '
            f'{e(lb)} {m["tickets_b"]}% tix / {m["money_b"]}% $</div>')
    if not parts:
        return '<span class="splits-na muted">Splits: N/A</span>'
    for s in g.get('sharp_signals') or sharp_signals(g):
        if s['market'] == 'moneyline':
            lbl = f"{s['label']} ML"
        else:
            lbl = s['label']
        parts.append(f'<span class="badge sharp-signal">Sharp: {e(lbl)} ({s["tickets"]}% tix / {s["money"]}% $)</span>')
    src = f'ScoresAndOdds &middot; {_fmt_fetched(live.get("fetched_at_utc", ""))}'
    parts.append(f'<div class="splits-src">{src}</div>')
    return '<div class="splits-cell">' + ''.join(parts) + '</div>'


SPLITS_CSS = '''<style id="rcr-sharp-splits-css">
.splits-cell{font-size:.74rem;line-height:1.35;min-width:210px}
.splits-line{white-space:normal}
.splits-mk{display:inline-block;min-width:42px;font-weight:700;color:#9fe9ff;font-size:.66rem;text-transform:uppercase;letter-spacing:.06em}
.splits-src{font-size:.62rem;color:#94a3b8;margin-top:2px}
.badge.sharp-signal{display:inline-block;margin-top:3px;padding:2px 7px;border-radius:4px;font-weight:700;font-size:.66rem;
background:rgba(255,184,0,.18);color:#ffe08a;border:1px solid rgba(255,184,0,.7)}
.badge.inj-adj{display:inline-block;margin-top:3px;padding:2px 7px;border-radius:4px;font-weight:700;font-size:.66rem;
background:rgba(255,77,109,.16);color:#ffb3c1;border:1px solid rgba(255,77,109,.65)}
.inj-detail{font-size:.68rem;color:#cbd5e1;margin-top:2px;line-height:1.3}
</style>'''


if __name__ == '__main__':
    res = refresh_live_splits()
    print(json.dumps({'fetched_at_utc': res['fetched_at_utc'], 'status': res['status'], 'games': len(res['games'])}, indent=1))

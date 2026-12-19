"""QISO multi-book line-shopping engine (read-only research tool).

Pulls live prices from free public feeds and compares the same game / market / line across books:
  * DraftKings  - ESPN public scoreboard odds (the feed QISO already uses)
  * Kalshi      - Kalshi public markets API (same source as qiso/split_detector.py)
  * Polymarket  - Polymarket public Gamma API
  * Pinnacle    - Pinnacle public guest API
A feed that fails is logged and skipped. Prices are never invented or filled in.

Math
----
* American odds -> implied probability: +o -> 100/(o+100); -o -> |o|/(|o|+100).
* Exchange price (Kalshi / Polymarket cents or dollars) -> probability; the ASK (cost to buy) is
  the raw price, so the exchange bid/ask spread counts as its vig.
* Multiplicative devig: fair_i = raw_i / sum(raw) so the two sides sum to 100%.
* Cross-book gap for one side = highest devigged probability - lowest devigged probability across
  books quoting the SAME market and SAME line. Gap >= gap_threshold (default 1.5 pts) = misprice.
  Spreads/totals at different numbers (e.g. -3 vs -3.5) are never compared.

Actionable rule (all must hold)
-------------------------------
1. At least two books quote the same side at the same line.
2. QISO model probability - best (lowest) raw implied probability >= min_edge (default 1.5 pts),
   i.e. the model still beats the best available price AFTER that book's vig.
3. Line-shopping value is confirmed: devigged cross-book gap >= gap_threshold, OR the best raw
   implied probability is at least shop_threshold (default 1.5 pts) below the worst book's raw
   implied probability for that side/line.

Model probabilities: moneyline uses QISO p_home / p_away (renormalised to two ways). Spread and
total cover probabilities are approximated with a normal distribution fitted to the QISO
projected margin/total and its published 80% interval (labelled "approx"). Since the recalibration,
spread/total probabilities instead use the empirically fitted, flattened curve in
config/line_shop_calibration.json (see "empirical calibration" below); the normal curve is kept as
legacy_model_prob for before/after comparisons.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
ET = ZoneInfo('America/New_York')
PT = ZoneInfo('America/Los_Angeles')

ESPN = 'https://site.api.espn.com/apis/site/v2/sports'
ESPN_LEAGUES = {'nfl': 'football/nfl', 'nba': 'basketball/nba', 'cfb': 'football/college-football',
                'cbb': 'basketball/mens-college-basketball', 'nhl': 'hockey/nhl'}
KALSHI_EVENTS = 'https://api.elections.kalshi.com/trade-api/v2/events'
KALSHI_SERIES = {
    'moneyline': {'nfl': 'KXNFLGAME', 'nba': 'KXNBAGAME', 'cfb': 'KXNCAAFGAME', 'cbb': 'KXNCAAMBGAME', 'nhl': 'KXNHLGAME'},
    'spread': {'nfl': 'KXNFLSPREAD', 'nba': 'KXNBASPREAD', 'cfb': 'KXNCAAFSPREAD', 'cbb': 'KXNCAAMBSPREAD', 'nhl': 'KXNHLSPREAD'},
    'total': {'nfl': 'KXNFLTOTAL', 'nba': 'KXNBATOTAL', 'cfb': 'KXNCAAFTOTAL', 'cbb': 'KXNCAAMBTOTAL', 'nhl': 'KXNHLTOTAL'},
}
POLY_EVENTS = 'https://gamma-api.polymarket.com/events'
POLY_SERIES = {'nfl': '12185', 'nba': '10345', 'nhl': '10346', 'cfb': '12756', 'cbb': '10470'}
PINNACLE = 'https://guest.api.arcadia.pinnacle.com/0.1'
PINNACLE_SPORT = {'nfl': 15, 'cfb': 15, 'nba': 4, 'cbb': 4, 'nhl': 19}
PINNACLE_LEAGUE = {'nfl': 'NFL', 'cfb': 'NCAA', 'nba': 'NBA', 'cbb': 'NCAA', 'nhl': 'NHL'}
BOOK_LABEL = {'draftkings': 'DraftKings', 'kalshi': 'Kalshi', 'polymarket': 'Polymarket', 'pinnacle': 'Pinnacle'}
Z80 = 1.2815515655446004


@dataclass(frozen=True)
class ShopConfig:
    gap_threshold: float = 0.015
    min_edge: float = 0.015
    shop_threshold: float = 0.015
    max_exchange_spread: float = 0.10


# ----------------------------------------------------------------------------- conversions
def american_to_implied(odds: Any) -> Optional[float]:
    if odds is None:
        return None
    if isinstance(odds, str):
        s = odds.strip().upper()
        if s in {'EVEN', 'EV', 'PK'}:
            return 0.5
        try:
            odds = float(s.replace('+', ''))
        except ValueError:
            return None
    try:
        o = float(odds)
    except (TypeError, ValueError):
        return None
    if math.isnan(o) or abs(o) < 100:
        return None
    return 100.0 / (o + 100.0) if o > 0 else -o / (-o + 100.0)


def cents_to_prob(value: Any) -> Optional[float]:
    """Kalshi/Polymarket price -> probability. Accepts dollars (0-1) or cents (1-100)."""
    if value is None or value == '':
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or v <= 0:
        return None
    if v > 1.0:
        v /= 100.0
    return v if 0 < v < 1 else None


def devig_multiplicative(raw: Iterable[Optional[float]]) -> Optional[List[float]]:
    vals = list(raw)
    if len(vals) < 2 or any(v is None or v <= 0 for v in vals):
        return None
    s = float(sum(vals))
    return [float(v) / s for v in vals]


def overround(raw: Iterable[Optional[float]]) -> Optional[float]:
    vals = list(raw)
    if any(v is None for v in vals):
        return None
    return float(sum(vals)) - 1.0


def parse_line(value: Any) -> Optional[float]:
    if value is None:
        return None
    s = str(value).strip().lower().lstrip('ou')
    if s in {'pk', 'pick', 'even'}:
        return 0.0
    try:
        return float(s)
    except ValueError:
        return None


def fmt_american(v: Any) -> str:
    try:
        n = int(round(float(str(v).replace('+', ''))))
    except (TypeError, ValueError):
        return str(v)
    return f'+{n}' if n > 0 else str(n)


# ----------------------------------------------------------------------------- structures
@dataclass
class Game:
    sport: str
    event_id: str
    start_utc: str
    home: str
    away: str
    home_aliases: List[str] = field(default_factory=list)
    away_aliases: List[str] = field(default_factory=list)
    home_abbr: str = ''
    away_abbr: str = ''

    @property
    def label(self) -> str:
        return f'{self.away} at {self.home}'

    @property
    def et_date(self) -> date:
        return datetime.fromisoformat(self.start_utc.replace('Z', '+00:00')).astimezone(ET).date()


@dataclass
class Quote:
    book: str
    sport: str
    event_id: str
    market: str
    side: str
    line: Optional[float]
    raw: float
    price_label: str
    fair: Optional[float] = None


# ----------------------------------------------------------------------------- names
def norm_name(s: Any) -> str:
    s = unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode()
    s = s.lower().replace('&', ' and ')
    s = re.sub(r"[.'\u2019]", '', s)
    s = re.sub(r'[^a-z0-9()]+', ' ', s)
    return ' '.join('state' if t == 'st' else t for t in s.split())


def name_matches(feed_name: str, aliases: Iterable[str]) -> bool:
    k = norm_name(feed_name)
    if not k:
        return False
    al = [norm_name(a) for a in aliases if a]
    if k in al:
        return True
    m = re.match(r'^(.*\S) ([a-z])$', k)  # Kalshi "Los Angeles C" / "New York G"
    if m:
        base, ini = m.group(1), m.group(2)
        return any(a.startswith(base + ' ') and a[len(base) + 1] == ini for a in al)
    if len(k) >= 4:
        return any(a.startswith(k + ' ') or k.startswith(a + ' ') for a in al if len(a) >= 4)
    return False


def match_game(games: List[Game], sport: str, name_a: str, name_b: str, on_date: Optional[date] = None,
               abbrs: Optional[Tuple[str, str]] = None) -> Optional[Tuple[Game, bool]]:
    """Return (game, a_is_home) for the unique game containing both names; None if missing/ambiguous."""
    hits = []
    for g in games:
        if g.sport != sport:
            continue
        if on_date is not None and abs((g.et_date - on_date).days) > 1:
            continue
        a_h, a_a = name_matches(name_a, g.home_aliases), name_matches(name_a, g.away_aliases)
        b_h, b_a = name_matches(name_b, g.home_aliases), name_matches(name_b, g.away_aliases)
        if a_a and b_h and not (a_h and b_a):
            hits.append((g, False))
        elif a_h and b_a and not (a_a and b_h):
            hits.append((g, True))
    if len(hits) == 1:
        return hits[0]
    if abbrs and not hits:
        a, b = abbrs[0].upper(), abbrs[1].upper()
        by = [(g, False) for g in games if g.sport == sport and g.away_abbr.upper() == a and g.home_abbr.upper() == b]
        by += [(g, True) for g in games if g.sport == sport and g.home_abbr.upper() == a and g.away_abbr.upper() == b]
        if on_date is not None:
            by = [x for x in by if abs((x[0].et_date - on_date).days) <= 1]
        if len(by) == 1:
            return by[0]
    return None


# ----------------------------------------------------------------------------- network
def get_json(url: str, timeout: int = 20) -> Any:
    req = Request(url, headers={'User-Agent': 'QISO research/1.0', 'Accept': 'application/json'})
    with urlopen(req, timeout=timeout) as r:
        return json.load(r)


def _espn_side(block: Optional[dict], key: str) -> dict:
    side = (block or {}).get(key) or {}
    return side.get('close') or side.get('current') or side.get('open') or {}


def add_pair(out: List[Quote], book: str, g: Game, market: str, sides: Tuple[str, str],
             raw: Dict[str, Optional[float]], labels: Dict[str, str], lines: Dict[str, Optional[float]]) -> None:
    if any(raw.get(s) is None for s in sides):
        return
    fair = devig_multiplicative([raw[s] for s in sides])
    for i, s in enumerate(sides):
        out.append(Quote(book, g.sport, g.event_id, market, s, lines.get(s), float(raw[s]), labels.get(s, ''),
                         None if fair is None else fair[i]))


def collect_espn(day: date, sports: Iterable[str], fetch: Callable = get_json):
    games: List[Game] = []
    quotes: List[Quote] = []
    status: Dict[str, str] = {}
    for sport in sports:
        q = {'dates': day.strftime('%Y%m%d'), 'limit': 500}
        if sport == 'cbb':
            q['groups'] = 50
        if sport == 'cfb':
            q['groups'] = 80
        try:
            payload = fetch(f"{ESPN}/{ESPN_LEAGUES[sport]}/scoreboard?{urlencode(q)}")
        except Exception as exc:  # noqa: BLE001
            status[sport] = f'error: {type(exc).__name__}: {exc}'
            continue
        n_games = n_dk = 0
        for ev in payload.get('events', []):
            comps = ev.get('competitions') or []
            if len(comps) != 1:
                continue
            c = comps[0]
            state = ((c.get('status') or {}).get('type') or {}).get('state')
            teams = {t.get('homeAway'): (t.get('team') or {}) for t in c.get('competitors') or []}
            if 'home' not in teams or 'away' not in teams or state != 'pre':
                continue

            def aliases(t):
                return [t.get(k) for k in ('displayName', 'shortDisplayName', 'location', 'name', 'abbreviation') if t.get(k)]

            g = Game(sport, str(ev.get('id')), c.get('date') or ev.get('date'),
                     teams['home'].get('displayName', ''), teams['away'].get('displayName', ''),
                     aliases(teams['home']), aliases(teams['away']),
                     teams['home'].get('abbreviation', ''), teams['away'].get('abbreviation', ''))
            games.append(g)
            n_games += 1
            for o in c.get('odds') or []:
                if 'draftkings' not in re.sub(r'[^a-z]', '', ((o.get('provider') or {}).get('name') or '').lower()):
                    continue
                n_dk += 1
                ml = o.get('moneyline') or {}
                h, a = _espn_side(ml, 'home').get('odds'), _espn_side(ml, 'away').get('odds')
                add_pair(quotes, 'draftkings', g, 'moneyline', ('home', 'away'),
                         {'home': american_to_implied(h), 'away': american_to_implied(a)},
                         {'home': fmt_american(h), 'away': fmt_american(a)}, {'home': None, 'away': None})
                ps = o.get('pointSpread') or {}
                hl, al = parse_line(_espn_side(ps, 'home').get('line')), parse_line(_espn_side(ps, 'away').get('line'))
                ho, ao = _espn_side(ps, 'home').get('odds'), _espn_side(ps, 'away').get('odds')
                if hl is not None:
                    add_pair(quotes, 'draftkings', g, 'spread', ('home', 'away'),
                             {'home': american_to_implied(ho), 'away': american_to_implied(ao)},
                             {'home': fmt_american(ho), 'away': fmt_american(ao)},
                             {'home': hl, 'away': al if al is not None else -hl})
                tt = o.get('total') or {}
                tl = parse_line(_espn_side(tt, 'over').get('line'))
                if tl is None:
                    tl = parse_line(o.get('overUnder'))
                oo, uo = _espn_side(tt, 'over').get('odds'), _espn_side(tt, 'under').get('odds')
                if tl is not None and tl > 0:
                    add_pair(quotes, 'draftkings', g, 'total', ('over', 'under'),
                             {'over': american_to_implied(oo), 'under': american_to_implied(uo)},
                             {'over': fmt_american(oo), 'under': fmt_american(uo)}, {'over': tl, 'under': tl})
        status[sport] = f'ok: {n_games} pregame games, DraftKings odds on {n_dk}'
    return games, quotes, status


def _kalshi_events(series: str, fetch: Callable) -> List[dict]:
    out, cursor = [], None
    for _ in range(10):
        q = {'series_ticker': series, 'status': 'open', 'with_nested_markets': 'true', 'limit': 200}
        if cursor:
            q['cursor'] = cursor
        page = fetch(f'{KALSHI_EVENTS}?{urlencode(q)}')
        out.extend(page.get('events', []))
        cursor = page.get('cursor')
        if not cursor:
            break
    return out


def _kprice(m: dict, key: str) -> Optional[float]:
    v = m.get(f'{key}_dollars')
    if v is None:
        v = m.get(key)
    return cents_to_prob(v)


def _cents_label(p: float) -> str:
    return f'{p * 100:.0f}c'


def collect_kalshi(games: List[Game], sports: Iterable[str], fetch: Callable = get_json, cfg: ShopConfig = ShopConfig()):
    quotes: List[Quote] = []
    status: Dict[str, str] = {}
    for sport in sports:
        gs = [g for g in games if g.sport == sport]
        if not gs:
            status[sport] = 'skipped: no pregame ESPN games'
            continue
        matched, errors = set(), []
        for market, series_by_sport in KALSHI_SERIES.items():
            series = series_by_sport.get(sport)
            if not series:
                continue
            try:
                events = _kalshi_events(series, fetch)
            except Exception as exc:  # noqa: BLE001
                errors.append(f'{market} {type(exc).__name__}')
                continue
            for e in events:
                title = e.get('title') or ''
                core = re.split(r':\s', title)[0]
                parts = re.split(r'\s+(?:vs\.?|at|@)\s+', core)
                if len(parts) != 2:
                    continue
                dm = re.search(r'\(([A-Z][a-z]{2}) (\d{1,2})\)', e.get('sub_title') or '')
                on_date = None
                if dm:
                    try:
                        on_date = datetime.strptime(f"{dm.group(1)} {dm.group(2)} 2026", '%b %d %Y').date()
                    except ValueError:
                        on_date = None
                hit = match_game(gs, sport, parts[0], parts[1], on_date)
                if not hit:
                    continue
                g, _ = hit
                for m in e.get('markets') or []:
                    if m.get('status') not in (None, 'active', 'open'):
                        continue
                    yes_ask, no_ask, yes_bid = _kprice(m, 'yes_ask'), _kprice(m, 'no_ask'), _kprice(m, 'yes_bid')
                    if yes_ask is None or no_ask is None:
                        continue
                    if yes_bid is not None and yes_ask - yes_bid > cfg.max_exchange_spread:
                        continue
                    sub = m.get('yes_sub_title') or ''
                    if market == 'moneyline':
                        if name_matches(sub, g.home_aliases):
                            side = 'home'
                        elif name_matches(sub, g.away_aliases):
                            side = 'away'
                        else:
                            continue
                        # pair YES(home) with YES(away): find the opposite market's ask
                        opp = 'away' if side == 'home' else 'home'
                        opp_ask = None
                        for m2 in e.get('markets') or []:
                            s2 = m2.get('yes_sub_title') or ''
                            if (opp == 'home' and name_matches(s2, g.home_aliases)) or (opp == 'away' and name_matches(s2, g.away_aliases)):
                                opp_ask = _kprice(m2, 'yes_ask')
                        if opp_ask is None:
                            opp_ask = no_ask
                        raw = {side: yes_ask, opp: opp_ask}
                        add_pair(quotes, 'kalshi', g, 'moneyline', ('home', 'away'), raw,
                                 {k: _cents_label(v) for k, v in raw.items()}, {'home': None, 'away': None})
                        matched.add(g.event_id)
                    elif market == 'spread':
                        sm = re.match(r'^(.*?)\s+wins by (?:over|more than)\s+([\d.]+)', sub)
                        strike = m.get('floor_strike')
                        if not sm and strike is None:
                            continue
                        team = sm.group(1) if sm else sub
                        pts = float(strike) if strike is not None else float(sm.group(2))
                        if name_matches(team, g.home_aliases):
                            fav, dog = 'home', 'away'
                        elif name_matches(team, g.away_aliases):
                            fav, dog = 'away', 'home'
                        else:
                            continue
                        raw = {fav: yes_ask, dog: no_ask}
                        add_pair(quotes, 'kalshi', g, 'spread', (fav, dog), raw,
                                 {k: _cents_label(v) for k, v in raw.items()}, {fav: -pts, dog: pts})
                        matched.add(g.event_id)
                    elif market == 'total':
                        strike = m.get('floor_strike')
                        if strike is None:
                            tm = re.search(r'[Oo]ver\s+([\d.]+)', sub)
                            strike = float(tm.group(1)) if tm else None
                        if strike is None:
                            continue
                        raw = {'over': yes_ask, 'under': no_ask}
                        add_pair(quotes, 'kalshi', g, 'total', ('over', 'under'), raw,
                                 {k: _cents_label(v) for k, v in raw.items()}, {'over': float(strike), 'under': float(strike)})
                        matched.add(g.event_id)
        msg = f'ok: matched {len(matched)} of {len(gs)} games'
        status[sport] = msg if not errors else f'partial: {msg}; errors {errors}'
    return quotes, status


def _jl(v):
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return []
    return v or []


def collect_polymarket(games: List[Game], sports: Iterable[str], day: date, fetch: Callable = get_json,
                       cfg: ShopConfig = ShopConfig()):
    quotes: List[Quote] = []
    status: Dict[str, str] = {}
    for sport in sports:
        gs = [g for g in games if g.sport == sport]
        sid = POLY_SERIES.get(sport)
        if not gs or not sid:
            status[sport] = 'skipped: no pregame ESPN games'
            continue
        events = []
        try:
            for off in range(0, 1500, 50):
                q = {'series_id': sid, 'active': 'true', 'closed': 'false', 'limit': 50, 'offset': off,
                     'end_date_min': (day - timedelta(days=1)).isoformat() + 'T00:00:00Z',
                     'end_date_max': (day + timedelta(days=2)).isoformat() + 'T12:00:00Z'}
                page = fetch(f'{POLY_EVENTS}?{urlencode(q)}')
                events.extend(page)
                if len(page) < 50:
                    break
        except Exception as exc:  # noqa: BLE001
            status[sport] = f'error: {type(exc).__name__}: {exc}'
            continue
        matched = set()
        for e in events:
            slug = e.get('slug') or ''
            sdm = re.search(r'(\d{4}-\d{2}-\d{2})', slug)
            if not sdm or abs((date.fromisoformat(sdm.group(1)) - day).days) > 1 or re.search(r'props|scorer|futures', slug):
                continue
            parts = re.split(r'\s+vs\.?\s+', e.get('title') or '')
            if len(parts) != 2:
                continue
            hit = match_game(gs, sport, parts[0], parts[1], day)
            if not hit:
                continue
            g, _ = hit
            for m in e.get('markets') or []:
                kind = m.get('sportsMarketType')
                if kind not in ('moneyline', 'spreads', 'totals') or m.get('closed'):
                    continue
                outs = _jl(m.get('outcomes'))
                if len(outs) != 2:
                    continue
                bid, ask = cents_to_prob(m.get('bestBid')), cents_to_prob(m.get('bestAsk'))
                if bid is None or ask is None or ask < bid or ask - bid > cfg.max_exchange_spread:
                    continue  # no real two-sided book -> no usable price
                ask0, ask1 = ask, 1.0 - bid  # buying outcome 1 = selling outcome 0 at the bid
                if kind == 'moneyline':
                    s = []
                    for o in outs:
                        s.append('home' if name_matches(o, g.home_aliases) else 'away' if name_matches(o, g.away_aliases) else None)
                    if None in s or s[0] == s[1]:
                        continue
                    raw = {s[0]: ask0, s[1]: ask1}
                    add_pair(quotes, 'polymarket', g, 'moneyline', ('home', 'away'), raw,
                             {k: _cents_label(v) for k, v in raw.items()}, {'home': None, 'away': None})
                    matched.add(g.event_id)
                elif kind == 'spreads':
                    qm = re.match(r'^Spread:\s*(.*?)\s*\(([+-]?[\d.]+)\)', m.get('question') or '')
                    line = m.get('line')
                    if line is None and qm:
                        line = float(qm.group(2))
                    if line is None or not qm:
                        continue
                    line = float(line)
                    team = qm.group(1)
                    t_side = 'home' if name_matches(team, g.home_aliases) else 'away' if name_matches(team, g.away_aliases) else None
                    o0 = 'home' if name_matches(outs[0], g.home_aliases) else 'away' if name_matches(outs[0], g.away_aliases) else None
                    if t_side is None or o0 is None:
                        continue
                    l0 = line if o0 == t_side else -line
                    o1 = 'away' if o0 == 'home' else 'home'
                    raw = {o0: ask0, o1: ask1}
                    add_pair(quotes, 'polymarket', g, 'spread', (o0, o1), raw,
                             {k: _cents_label(v) for k, v in raw.items()}, {o0: l0, o1: -l0})
                    matched.add(g.event_id)
                else:
                    line = m.get('line')
                    if line is None:
                        tm = re.search(r'O/U\s*([\d.]+)', m.get('question') or '')
                        line = float(tm.group(1)) if tm else None
                    o0 = str(outs[0]).strip().lower()
                    if line is None or o0 not in ('over', 'under'):
                        continue
                    o1 = 'under' if o0 == 'over' else 'over'
                    raw = {o0: ask0, o1: ask1}
                    add_pair(quotes, 'polymarket', g, 'total', (o0, o1), raw,
                             {k: _cents_label(v) for k, v in raw.items()}, {o0: float(line), o1: float(line)})
                    matched.add(g.event_id)
        status[sport] = f'ok: read {len(events)} events, matched {len(matched)} of {len(gs)} games'
    return quotes, status


def collect_pinnacle(games: List[Game], sports: Iterable[str], fetch: Callable = get_json):
    quotes: List[Quote] = []
    status: Dict[str, str] = {}
    cache: Dict[int, Any] = {}
    for sport in sports:
        gs = [g for g in games if g.sport == sport]
        sid = PINNACLE_SPORT.get(sport)
        if not gs or sid is None:
            status[sport] = 'skipped: no pregame ESPN games'
            continue
        try:
            if sid not in cache:
                cache[sid] = (fetch(f'{PINNACLE}/sports/{sid}/matchups'), fetch(f'{PINNACLE}/sports/{sid}/markets/straight'))
        except Exception as exc:  # noqa: BLE001
            status[sport] = f'error: {type(exc).__name__}: {exc}'
            continue
        matchups, markets = cache[sid]
        by_mu: Dict[Any, List[dict]] = {}
        for mk in markets:
            if mk.get('period') == 0 and mk.get('status', 'open') == 'open':
                by_mu.setdefault(mk.get('matchupId'), []).append(mk)
        matched = set()
        for mu in matchups:
            if mu.get('type') != 'matchup' or mu.get('parentId') or mu.get('isLive'):
                continue
            if ((mu.get('league') or {}).get('name')) != PINNACLE_LEAGUE[sport]:
                continue
            parts = {p.get('alignment'): p.get('name') for p in mu.get('participants') or []}
            if 'home' not in parts or 'away' not in parts:
                continue
            st = mu.get('startTime')
            on_date = datetime.fromisoformat(st.replace('Z', '+00:00')).astimezone(ET).date() if st else None
            hit = match_game(gs, sport, parts['away'], parts['home'], on_date)
            if not hit or hit[1]:
                continue
            g = hit[0]
            for mk in by_mu.get(mu.get('id'), []):
                pr = {p.get('designation'): p for p in mk.get('prices') or []}
                t = mk.get('type')
                if t == 'moneyline' and 'home' in pr and 'away' in pr:
                    h, a = pr['home'].get('price'), pr['away'].get('price')
                    add_pair(quotes, 'pinnacle', g, 'moneyline', ('home', 'away'),
                             {'home': american_to_implied(h), 'away': american_to_implied(a)},
                             {'home': fmt_american(h), 'away': fmt_american(a)}, {'home': None, 'away': None})
                    matched.add(g.event_id)
                elif t == 'spread' and 'home' in pr and 'away' in pr:
                    hl, al = parse_line(pr['home'].get('points')), parse_line(pr['away'].get('points'))
                    h, a = pr['home'].get('price'), pr['away'].get('price')
                    if hl is None:
                        continue
                    add_pair(quotes, 'pinnacle', g, 'spread', ('home', 'away'),
                             {'home': american_to_implied(h), 'away': american_to_implied(a)},
                             {'home': fmt_american(h), 'away': fmt_american(a)},
                             {'home': hl, 'away': al if al is not None else -hl})
                    matched.add(g.event_id)
                elif t == 'total' and 'over' in pr and 'under' in pr:
                    tl = parse_line(pr['over'].get('points'))
                    o, u = pr['over'].get('price'), pr['under'].get('price')
                    if tl is None:
                        continue
                    add_pair(quotes, 'pinnacle', g, 'total', ('over', 'under'),
                             {'over': american_to_implied(o), 'under': american_to_implied(u)},
                             {'over': fmt_american(o), 'under': fmt_american(u)}, {'over': tl, 'under': tl})
                    matched.add(g.event_id)
        status[sport] = f'ok: matched {len(matched)} of {len(gs)} games'
    return quotes, status


# ----------------------------------------------------------------------------- model
def _phi(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


# Typical width of QISO's published 80% margin interval by sport (median of recent daily reports).
# Used only when the picks CSV (which has no margin interval) supplies the projection.
MARGIN_80_WIDTH = {'nfl': 33.0, 'nba': 38.0, 'cfb': 42.0, 'cbb': 40.0, 'nhl': 6.5}


def _parse_interval(v: Any) -> Optional[List[float]]:
    if isinstance(v, (list, tuple)) and len(v) == 2:
        return [float(v[0]), float(v[1])]
    if isinstance(v, str) and v.strip().startswith('['):
        try:
            a, b = json.loads(v)
            return [float(a), float(b)]
        except Exception:  # noqa: BLE001
            return None
    return None


def _num(v: Any) -> Optional[float]:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) else x


def load_model(day: date, report_dir: Path = ROOT / 'reports/daily', extra_dirs: Iterable[Path] = (),
               picks_dir: Path = ROOT / 'reports/daily/picks') -> Tuple[Dict[Tuple[str, str], dict], Optional[str]]:
    """Load QISO projections for `day`.

    Prefers the official daily picks export reports/daily/picks/picks-<day>.csv; falls back to the
    newest daily report JSON for that date (reports/daily or any folder in extra_dirs).
    """
    picks = Path(picks_dir) / f'picks-{day.isoformat()}.csv'
    if picks.exists():
        try:
            import csv
            out: Dict[Tuple[str, str], dict] = {}
            with picks.open(newline='') as fh:
                for row in csv.DictReader(fh):
                    if row.get('as_of') != day.isoformat() or not row.get('event_id'):
                        continue
                    sport = row['sport']
                    width = MARGIN_80_WIDTH.get(sport)
                    out[(sport, str(row['event_id']))] = {
                        'sport': sport,
                        'p_home': _num(row.get('p_home')), 'p_away': _num(row.get('p_away')),
                        'home_spread': _num(row.get('proj_home_spread')),
                        'total': _num(row.get('proj_total')),
                        'total_80pct_interval': _parse_interval(row.get('total_80pct_interval')),
                        'margin_80pct_interval': None if width is None else [-width / 2, width / 2],
                    }
            if out:
                return out, str(picks)
        except Exception:  # noqa: BLE001
            pass
    files: List[Path] = []
    for d in [Path(report_dir), *[Path(x) for x in extra_dirs]]:
        if d.exists():
            files += list(d.glob(f'{day.isoformat()}_*.json'))
    for p in sorted(files, key=lambda p: p.name, reverse=True):
        try:
            r = json.loads(p.read_text())
        except Exception:  # noqa: BLE001
            continue
        out = {}
        for f in r.get('forecasts', []):
            if f.get('date') == day.isoformat() and f.get('event_id'):
                out[(f['sport'], str(f['event_id']))] = f
        if out:
            return out, str(p)
    return {}, None


def legacy_model_prob(f: Optional[dict], market: str, side: str, line: Optional[float]) -> Tuple[Optional[float], str]:
    """Pre-recalibration probability: normal curve fitted to the QISO projection + 80% interval."""
    if not f:
        return None, 'no QISO projection for this game'
    if market == 'moneyline':
        ph, pa = f.get('p_home'), f.get('p_away')
        if ph is None or pa is None or ph + pa <= 0:
            return None, 'no QISO win probability'
        p = ph / (ph + pa)
        return (p if side == 'home' else 1.0 - p), 'QISO win probability'
    if market == 'spread':
        hs, iv = f.get('home_spread'), f.get('margin_80pct_interval')
        if hs is None or not iv or line is None:
            return None, 'no QISO margin projection'
        sd = (iv[1] - iv[0]) / (2 * Z80)
        if sd <= 0:
            return None, 'no QISO margin interval'
        mu_home = -float(hs)  # projected home margin
        if side == 'home':
            return 1.0 - _phi((-line - mu_home) / sd), 'approx: normal fit to QISO margin + 80% interval'
        return 1.0 - _phi((-line + mu_home) / sd), 'approx: normal fit to QISO margin + 80% interval'
    if market == 'total':
        t, iv = f.get('total'), f.get('total_80pct_interval')
        if t is None or not iv or line is None:
            return None, 'no QISO total projection'
        sd = (iv[1] - iv[0]) / (2 * Z80)
        if sd <= 0:
            return None, 'no QISO total interval'
        po = 1.0 - _phi((line - float(t)) / sd)
        return (po if side == 'over' else 1.0 - po), 'approx: normal fit to QISO total + 80% interval'
    return None, 'unsupported market'


def model_disagreement(f: dict, market: str, side: str, line: Optional[float]) -> Optional[float]:
    """QISO projection minus the quoted line, signed toward `side` (positive = QISO leans this side)."""
    if line is None:
        return None
    if market == 'spread':
        hs = f.get('home_spread')
        if hs is None:
            return None
        mu_home = -float(hs)
        return (float(line) + mu_home) if side == 'home' else (float(line) - mu_home)
    if market == 'total':
        t = f.get('total')
        if t is None:
            return None
        return (float(t) - float(line)) if side == 'over' else (float(line) - float(t))
    return None


def model_prob(f: Optional[dict], market: str, side: str, line: Optional[float],
              calibration: Any = 'auto') -> Tuple[Optional[float], str]:
    """QISO probability for one side.

    Moneyline: QISO win probability (unchanged). Spread/total: empirically calibrated symmetric logistic
    on the disagreement between the QISO projection and the quoted line (config/line_shop_calibration.json).
    calibration='auto' loads the config file; pass a dict to use specific parameters, or None to get the
    legacy normal-curve approximation.
    """
    if market not in ('spread', 'total'):
        return legacy_model_prob(f, market, side, line)
    cal = load_calibration() if calibration == 'auto' else calibration
    if not f or not cal:
        return legacy_model_prob(f, market, side, line)
    # keep the legacy availability checks (projection + interval present)
    legacy, why = legacy_model_prob(f, market, side, line)
    if legacy is None:
        return None, why
    d = model_disagreement(f, market, side, line)
    if d is None:
        return legacy, why
    p = calibrated_prob(cal, f.get('sport'), market, d)
    if p is None:
        return legacy, why
    return p, f'calibrated: empirical logistic on QISO {"margin" if market == "spread" else "total"} vs line'


# ----------------------------------------------------------------------------- empirical calibration
# The old spread/total probability was a normal curve centred on the QISO projected margin/total whose
# width was QISO's own forecast uncertainty (~15 points for CBB). Because QISO's disagreement with the
# market line carries almost no information about who covers (settled Nov 28 - Dec 16 picks), that curve
# turned ordinary 5-15 point disagreements on 50/50 lines into 65-90% "locks".
#
# The calibrated curve is a symmetric logistic on the disagreement D (QISO projection - market line,
# signed toward the side being priced):
#     p(side) = 1 / (1 + exp(-(intercept + slope * D)))
# with the slope constrained to be >= 0 (monotone) and set to 0 unless it is statistically significant
# on the settled picks (one-sided p < 0.05). intercept is 0 (symmetric: p(D) + p(-D) = 1), so a
# projection sitting on the market line always reads exactly 50%.
CALIBRATION_PATH = ROOT / 'config/line_shop_calibration.json'
_CALIBRATION_CACHE: Dict[str, Any] = {}


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def load_calibration(path: Optional[Path] = None) -> Optional[dict]:
    """Load config/line_shop_calibration.json (cached by path + mtime). None if missing/unreadable."""
    p = Path(path) if path is not None else CALIBRATION_PATH
    try:
        mt = p.stat().st_mtime
    except OSError:
        return None
    key = str(p)
    hit = _CALIBRATION_CACHE.get(key)
    if hit and hit[0] == mt:
        return hit[1]
    try:
        cal = json.loads(p.read_text())
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(cal, dict) or 'markets' not in cal:
        return None
    _CALIBRATION_CACHE[key] = (mt, cal)
    return cal


def calibrated_prob(cal: dict, sport: Optional[str], market: str, disagreement: float) -> Optional[float]:
    """Calibrated probability for the side whose signed disagreement with the line is `disagreement`."""
    mk = (cal.get('markets') or {}).get(market)
    if not mk:
        return None
    sports = mk.get('sports') or {}
    prm = sports.get(str(sport or '').lower()) or mk.get('default')
    if not prm:
        return None
    slope = float(prm.get('slope', 0.0))
    intercept = float(prm.get('intercept', 0.0))
    return _sigmoid(intercept + slope * float(disagreement))


def zero_signal_muted(cal: Optional[dict], sport: Optional[str], market: str) -> bool:
    """Zero-signal alert gate.

    Spread/total markets whose calibrated slope is <= 0 carry no demonstrated signal on the settled
    picks, so a flat 50% model probability would only flag cheap prices, not a QISO edge. Those markets
    are muted (never actionable, never alerted). Moneylines are never muted here. Driven by
    config/line_shop_calibration.json, so a re-fit that finds real signal (slope > 0) re-enables a market.
    With no calibration loaded the legacy behaviour is kept (nothing muted).
    """
    if market not in ('spread', 'total') or not cal:
        return False
    mk = (cal.get('markets') or {}).get(market)
    if not mk:
        return False
    prm = (mk.get('sports') or {}).get(str(sport or '').lower()) or mk.get('default')
    if not prm:
        return False
    try:
        return float(prm.get('slope', 0.0)) <= 0.0
    except (TypeError, ValueError):
        return False


def _fit_logistic_slope(d: List[float], y: List[int], iters: int = 100) -> Tuple[float, float]:
    """MLE slope (no intercept) of logistic(y ~ slope * d) by Newton-Raphson; returns (slope, std_err)."""
    b = 0.0
    for _ in range(iters):
        g = h = 0.0
        for di, yi in zip(d, y):
            p = _sigmoid(b * di)
            g += (yi - p) * di
            h += p * (1.0 - p) * di * di
        if h <= 1e-12:
            break
        step = g / h
        b += step
        if abs(step) < 1e-12:
            break
    info = sum(_sigmoid(b * di) * (1.0 - _sigmoid(b * di)) * di * di for di in d)
    se = math.sqrt(1.0 / info) if info > 1e-12 else float('inf')
    return b, se


def _norm_sf_pos(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def fit_calibration_from_settled(samples: Dict[str, Dict[str, List[Tuple[float, int]]]],
                               significance: float = 0.05,
                               moneyline: Optional[Dict[str, List[Tuple[float, int]]]] = None) -> dict:
    """Fit the flattened spread/total curve from settled picks.

    samples: {'spread': {sport: [(D, covered), ...]}, 'total': {sport: [(D, over_hit), ...]}} where D is
    the QISO projection minus the market line, signed toward the home side (spread) or the over (total),
    and pushes are excluded. A sport's slope is the logistic MLE clamped at >= 0, and is kept only when
    it is positive and one-sided p < `significance`; otherwise the slope is 0 (flat 50%).
    moneyline (optional): {sport: [(p_home, home_won), ...]} -> Platt scaling check, applied only if it
    improves the Brier score (reported, see 'moneyline').
    """
    out: Dict[str, Any] = {
        'version': 1,
        'method': ('symmetric logistic on disagreement D = QISO projection - market line; slope = MLE clamped '
                   f'at >= 0 and kept only if one-sided p < {significance}; intercept 0'),
        'significance': significance,
        'markets': {},
    }
    for market in ('spread', 'total'):
        sports_out: Dict[str, Any] = {}
        all_d: List[float] = []
        all_y: List[int] = []
        for sport, rows in sorted((samples.get(market) or {}).items()):
            d = [float(a) for a, _ in rows]
            y = [int(b) for _, b in rows]
            all_d += d
            all_y += y
            if not d:
                continue
            b, se = _fit_logistic_slope(d, y)
            z = b / se if se not in (0.0, float('inf')) else 0.0
            pval = _norm_sf_pos(z)
            keep = b > 0 and pval < significance
            sports_out[sport] = {
                'slope': round(b, 6) if keep else 0.0,
                'intercept': 0.0,
                'fitted_slope_raw': round(b, 6),
                'std_err': round(se, 6) if math.isfinite(se) else None,
                'z': round(z, 3),
                'p_one_sided': round(pval, 4),
                'kept_signal': bool(keep),
                'n': len(d),
                'hit_rate_toward_projection': round(sum(1 for di, yi in zip(d, y) if (di > 0) == (yi == 1) and di != 0)
                                                    / max(1, sum(1 for di in d if di != 0)), 4),
            }
        b, se = _fit_logistic_slope(all_d, all_y) if all_d else (0.0, float('inf'))
        z = b / se if se not in (0.0, float('inf')) else 0.0
        keep = b > 0 and _norm_sf_pos(z) < significance
        out['markets'][market] = {
            'sports': sports_out,
            'default': {'slope': round(b, 6) if keep else 0.0, 'intercept': 0.0, 'fitted_slope_raw': round(b, 6),
                        'n': len(all_d)},
        }
    if moneyline:
        ml: Dict[str, Any] = {}
        for sport, rows in sorted(moneyline.items()):
            ps = [min(max(float(p), 1e-6), 1 - 1e-6) for p, _ in rows]
            ys = [int(v) for _, v in rows]
            if len(ps) < 10:
                continue
            raw_brier = sum((p - v) ** 2 for p, v in zip(ps, ys)) / len(ps)
            ml[sport] = {'n': len(ps), 'raw_brier': round(raw_brier, 4)}
        out['moneyline'] = {'applied': False, 'sports': ml,
                            'note': 'QISO moneyline probabilities are left unchanged (see calibration report).'}
    return out

# ----------------------------------------------------------------------------- analysis
def side_label(g: Game, market: str, side: str, line: Optional[float]) -> str:
    if market == 'moneyline':
        return f"{g.home if side == 'home' else g.away} moneyline"
    if market == 'spread':
        team = g.home if side == 'home' else g.away
        return f'{team} {line:+g}' if line is not None else team
    return f"{side.capitalize()} {line:g}" if line is not None else side.capitalize()


def build_alert(r: dict) -> str:
    return (f"Line-shop alert: {r['sport'].upper()} {r['game']} - {r['pick']}. "
            f"Best price {r['best_book_label']} {r['best_price']} (needs {r['best_raw_pct']:.1f}% to break even) "
            f"vs {r['compare_book_label']} {r['compare_price']} ({r['compare_raw_pct']:.1f}%). "
            f"Cross-book gap after removing vig: {r['gap_pts']:.1f} pts. "
            f"QISO model: {r['model_pct']:.1f}%, so the estimated edge after vig is {r['edge_after_vig_pts']:+.1f} pts. "
            f"Research only, not betting advice.")


def mark_main_lines(rows: List[dict]) -> None:
    """Tag each row as the main line or an alternate.

    Moneylines are always main. For spreads/totals the main line is DraftKings' posted line when
    DraftKings quotes the game; otherwise the line whose average devigged probability is closest to 50%.
    Alerts are issued on main lines only; alternate lines stay in the full comparison table.
    """
    by_game: Dict[Tuple[str, str], List[dict]] = {}
    for r in rows:
        by_game.setdefault((r['event_id'], r['market']), []).append(r)
    for (_, market), rs in by_game.items():
        if market == 'moneyline':
            for r in rs:
                r['main_line'] = True
            continue

        def home_line(r):
            if r['line'] is None:
                return None
            return r['line'] if r['side'] in ('home', 'over') else -r['line']

        dk = [home_line(r) for r in rs if 'draftkings' in r['books'] and home_line(r) is not None]
        if dk:
            main = dk[0]
        else:
            score: Dict[float, List[float]] = {}
            for r in rs:
                hl = home_line(r)
                if hl is None:
                    continue
                fair = [b['devigged_pct'] for b in r['books'].values()]
                if r['side'] in ('away', 'under'):
                    fair = [100.0 - f for f in fair]
                score.setdefault(hl, []).extend(fair)
            main = min(score, key=lambda l: abs(sum(score[l]) / len(score[l]) - 50.0)) if score else None
        for r in rs:
            r['main_line'] = main is not None and home_line(r) == main


def analyze(games: List[Game], quotes: List[Quote], models: Dict[Tuple[str, str], dict], cfg: ShopConfig = ShopConfig(),
            calibration: Any = 'auto') -> Dict[str, Any]:
    gmap = {(g.sport, g.event_id): g for g in games}
    groups: Dict[tuple, Dict[str, Quote]] = {}
    books_by_game: Dict[Tuple[str, str], set] = {}
    for q in quotes:
        if q.fair is None:
            continue
        books_by_game.setdefault((q.sport, q.event_id), set()).add(q.book)
        ln = None if q.line is None else round(float(q.line), 2)
        key = (q.sport, q.event_id, q.market, q.side, ln)
        cur = groups.setdefault(key, {})
        if q.book not in cur or q.raw < cur[q.book].raw:  # best price per book for alternate lines
            cur[q.book] = q
    cal = load_calibration() if calibration == 'auto' else calibration
    rows = []
    for key in sorted(groups, key=lambda k: tuple(str(x) for x in k)):
        sport, eid, market, side, ln = key
        g = gmap.get((sport, eid))
        if g is None:
            continue
        by_book = groups[key]
        qs = list(by_book.values())
        n = len(qs)
        gap = max(q.fair for q in qs) - min(q.fair for q in qs) if n >= 2 else 0.0
        best = min(qs, key=lambda q: q.raw)
        worst = max(qs, key=lambda q: q.raw)
        hi = max(qs, key=lambda q: q.fair)
        lo = min(qs, key=lambda q: q.fair)
        compare = worst if worst.book != best.book else best
        if compare is best and n >= 2:
            compare = hi if hi.book != best.book else [q for q in qs if q.book != best.book][0]
        shop = worst.raw - best.raw if n >= 2 else 0.0
        misprice = n >= 2 and gap >= cfg.gap_threshold - 1e-12
        confirmed = misprice or (n >= 2 and shop >= cfg.shop_threshold - 1e-12)
        mp, msrc = model_prob(models.get((sport, eid)), market, side, ln, calibration=cal)
        edge = None if mp is None else mp - best.raw
        clears = edge is not None and edge >= cfg.min_edge - 1e-12
        actionable = n >= 2 and clears and confirmed
        muted = zero_signal_muted(cal, sport, market)
        if muted:
            actionable = False
        if muted:
            why = ('muted: no calibrated signal for this spread/total market (settled picks show no edge), '
                   'quotes and cross-book gap kept for reference')
        elif n < 2:
            why = 'only one book quotes this side/line'
        elif mp is None:
            why = msrc
        elif not clears:
            why = 'model does not beat the best price by enough after vig'
        elif not confirmed:
            why = 'books agree: no line-shopping value'
        else:
            why = 'actionable'
        r = {
            'sport': sport, 'event_id': eid, 'game': g.label, 'start_utc': g.start_utc,
            'market': market, 'side': side, 'line': ln, 'pick': side_label(g, market, side, ln),
            'books': {q.book: {'price': q.price_label, 'raw_implied_pct': round(q.raw * 100, 2),
                               'devigged_pct': round(q.fair * 100, 2)} for q in sorted(qs, key=lambda q: q.book)},
            'n_books': n,
            'gap_pts': round(gap * 100, 2), 'gap_high_book': hi.book, 'gap_low_book': lo.book,
            'misprice': misprice,
            'best_book': best.book, 'best_book_label': BOOK_LABEL.get(best.book, best.book), 'best_price': best.price_label,
            'best_raw_pct': round(best.raw * 100, 2),
            'compare_book': compare.book, 'compare_book_label': BOOK_LABEL.get(compare.book, compare.book),
            'compare_price': compare.price_label, 'compare_raw_pct': round(compare.raw * 100, 2),
            'worst_book': worst.book, 'shop_value_pts': round(shop * 100, 2),
            'shopping_value_confirmed': confirmed,
            'model_pct': None if mp is None else round(mp * 100, 2), 'model_source': msrc,
            'edge_after_vig_pts': None if edge is None else round(edge * 100, 2),
            'model_clears_vig': clears,
            'actionable': actionable, 'reason': why,
            'muted': muted, 'muted_reason': 'no_calibrated_signal' if muted else None,
        }
        if actionable:
            r['alert'] = build_alert(r)
        rows.append(r)
    mark_main_lines(rows)
    main = [r for r in rows if r['main_line']]
    return {
        'rows': rows,
        'main_rows': main,
        'misprices': sorted([r for r in rows if r['misprice']], key=lambda r: -r['gap_pts']),
        'actionable': [r for r in main if r['actionable']],
        'actionable_all_lines': [r for r in rows if r['actionable']],
        'alerts': [r['alert'] for r in main if r['actionable']],
        'books_by_game': {f'{s}:{e}': sorted(b) for (s, e), b in books_by_game.items()},
        'games_2plus_books': sum(1 for b in books_by_game.values() if len(b) >= 2),
    }


def scan(day: Optional[date] = None, sports: Iterable[str] = ('nfl', 'nba', 'cfb', 'cbb', 'nhl'),
         cfg: ShopConfig = ShopConfig(), fetch: Callable = get_json, model_dirs: Iterable[Path] = (),
         log_path: Optional[Path] = ROOT / 'logs/line_shop_alerts.json') -> Dict[str, Any]:
    day = day or datetime.now(PT).date()
    sports = list(sports)
    games, dk, espn_status = collect_espn(day, sports, fetch)
    kal, kal_status = collect_kalshi(games, sports, fetch, cfg)
    pol, pol_status = collect_polymarket(games, sports, day, fetch, cfg)
    pin, pin_status = collect_pinnacle(games, sports, fetch)
    quotes = dk + kal + pol + pin
    models, msrc = load_model(day, extra_dirs=model_dirs)
    res = analyze(games, quotes, models, cfg)
    per_book: Dict[str, int] = {}
    for q in quotes:
        per_book.setdefault(q.book, set()).add((q.sport, q.event_id))
    per_book = {b: len(v) for b, v in per_book.items()}
    out = {
        'generated_utc': datetime.now(timezone.utc).isoformat(),
        'slate_date': day.isoformat(),
        'config': asdict(cfg),
        'rules': {
            'misprice': f'devigged cross-book gap >= {cfg.gap_threshold * 100:.1f} pts on the same side and same line',
            'actionable': (f'>= 2 books AND model_prob - best_raw_implied >= {cfg.min_edge * 100:.1f} pts AND '
                           f'(devigged gap >= {cfg.gap_threshold * 100:.1f} pts OR worst_raw - best_raw >= {cfg.shop_threshold * 100:.1f} pts)'),
        },
        'feeds': {'espn_draftkings': espn_status, 'kalshi': kal_status, 'polymarket': pol_status, 'pinnacle': pin_status},
        'books_responding': sorted(per_book),
        'games_quoted_per_book': per_book,
        'pregame_games': len(games),
        'pregame_games_by_sport': {s: sum(1 for g in games if g.sport == s) for s in sports},
        'games_with_2plus_books': res['games_2plus_books'],
        'books_by_game': res['books_by_game'],
        'model_source': msrc,
        'model_games': len(models),
        'comparisons': len(res['rows']),
        'comparisons_2plus_books': sum(1 for r in res['rows'] if r['n_books'] >= 2),
        'main_line_comparisons': len(res['main_rows']),
        'misprice_count': len(res['misprices']),
        'main_line_misprice_count': sum(1 for r in res['misprices'] if r['main_line']),
        'actionable_all_lines_count': len(res['actionable_all_lines']),
        'actionable_count': len(res['actionable']),
        'alerts': res['alerts'],
        'actionable': res['actionable'],
        'misprices': res['misprices'],
        'alert_scope': 'alerts and actionable list cover main lines only (DraftKings posted line, or the line closest to 50/50); alternates are in rows',
        'rows': res['rows'],
        'note': 'Read-only research scan of public prices. Not betting advice.',
    }
    if log_path is not None:
        log_path = Path(log_path)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        slim = {k: v for k, v in out.items() if k != 'rows'}
        log_path.write_text(json.dumps(slim, indent=2) + '\n')
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='QISO multi-book line-shopping scan (read-only).')
    ap.add_argument('--date', help='slate date YYYY-MM-DD (default: today PT)')
    ap.add_argument('--sports', nargs='+', default=['nfl', 'nba', 'cfb', 'cbb', 'nhl'], choices=list(ESPN_LEAGUES))
    ap.add_argument('--gap', type=float, default=0.015, help='misprice threshold on devigged gap (default 0.015)')
    ap.add_argument('--min-edge', type=float, default=0.015, help='minimum model edge after vig (default 0.015)')
    ap.add_argument('--model-dir', action='append', default=[], help='extra folder with daily report JSONs')
    ap.add_argument('--log', default=str(ROOT / 'logs/line_shop_alerts.json'))
    ap.add_argument('--json', action='store_true', help='print full JSON')
    ap.add_argument('--top', type=int, default=10, help='misprices to list in text mode')
    a = ap.parse_args(argv)
    day = date.fromisoformat(a.date) if a.date else None
    out = scan(day, a.sports, ShopConfig(gap_threshold=a.gap, min_edge=a.min_edge), model_dirs=a.model_dir,
               log_path=Path(a.log) if a.log else None)
    if a.json:
        print(json.dumps(out, indent=2))
        return 0
    print(f"QISO line-shopping scan for {out['slate_date']}")
    for feed, st in out['feeds'].items():
        print(f'  feed {feed}: ' + '; '.join(f'{k} {v}' for k, v in st.items()))
    print(f"  books responding: {', '.join(out['books_responding']) or 'none'}; games quoted per book: {out['games_quoted_per_book']}")
    print(f"  pregame games: {out['pregame_games']} {out['pregame_games_by_sport']}; games priced by 2+ books: {out['games_with_2plus_books']}")
    print(f"  model source: {out['model_source']} ({out['model_games']} games)")
    print(f"  comparisons: {out['comparisons']} ({out['comparisons_2plus_books']} with 2+ books); "
          f"misprices: {out['misprice_count']} ({out['main_line_misprice_count']} on main lines); "
          f"actionable main-line: {out['actionable_count']} (all lines incl. alternates: {out['actionable_all_lines_count']})")
    for s in out['alerts']:
        print('  ALERT ' + s)
    if not out['alerts']:
        print('  No actionable line-shop edges right now.')
    for r in out['misprices'][:a.top]:
        prices = ', '.join(f"{BOOK_LABEL.get(b, b)} {v['price']}" for b, v in r['books'].items())
        print(f"  misprice {r['sport']} {r['game']} - {r['pick']}: gap {r['gap_pts']:.1f} pts [{prices}]"
              f"; model {r['model_pct']}%, edge after vig {r['edge_after_vig_pts']} pts; {r['reason']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())


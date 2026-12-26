"""NB-48: Human Intuition tab (/intuition) and /api/intuition.

Research & tracking only. The model sets the baseline; Peter logs his own read on a game
(agree / override / pass), the unmodeled factor behind it, and grades it later. The log lives in
its own file (data/human_intuition.json, overridable with QISO_INTUITION_LOG) and never reads or
writes tuning_v2 weights, the Kalshi gates, or any model file.

Every count shown is computed from real files:
  * screenshot archive -> image files actually present in data/intuition_screenshots/
  * today's board      -> qiso.versus.lined_games() (latest reports/daily/picks/picks-v2-*.csv)
  * intuition log      -> data/human_intuition.json
"""
from __future__ import annotations

import html
import json
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
INGEST_DIR_REL = 'data/intuition_screenshots/'
IMAGE_EXTS = {'.png', '.jpg', '.jpeg', '.webp', '.heic'}
ACTIONS = ('AGREE', 'OVERRIDE', 'PASS')
FACTORS = ('Injury/News Context', 'Coaching/Scheme', 'Motivation/Spot', 'Line/Market Feel', 'Pure Gut')
MARKETS = ('spread', 'moneyline', 'total')
GRADES = ('WIN', 'LOSS', 'PUSH', 'PENDING')
PT = ZoneInfo('America/Los_Angeles')
_LOCK = threading.Lock()

# Findings from the NB-48 discovery pass (Dec 26, 2026). Recorded as checked facts, not counts of picks.
DISCOVERY_NOTES = [
    'Earlier check (Dec 26, 2026, before these slips arrived): no past-pick screenshot archive on the box, in the bot store, or in Dropbox.',
    'Dec 26, 2026: Peter sent 20 bet-slip screenshots in chat; all 20 were copied into data/intuition_screenshots/ and transcribed into data/intuition_seed_slips.json.',
]


def log_path() -> Path:
    return Path(os.environ.get('QISO_INTUITION_LOG') or (ROOT / 'data' / 'human_intuition.json'))


def ingest_dir() -> Path:
    return Path(os.environ.get('QISO_INTUITION_SCREENSHOTS') or (ROOT / 'data' / 'intuition_screenshots'))


# ------------------------------------------------------------------ storage
def load_entries() -> List[Dict[str, Any]]:
    p = log_path()
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
    except Exception:
        return []
    entries = data.get('entries') if isinstance(data, dict) else data
    return [e for e in (entries or []) if isinstance(e, dict)]


def _save_entries(entries: List[Dict[str, Any]]) -> None:
    p = log_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + '.tmp')
    tmp.write_text(json.dumps({'version': 1, 'entries': entries}, indent=2, ensure_ascii=False), encoding='utf-8')
    os.replace(tmp, p)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _pt_label(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).astimezone(PT).strftime('%b %d, %Y %I:%M %p PT').replace(' 0', ' ')
    except Exception:
        return iso


# ------------------------------------------------------------------ validation
def _clean(v: Any, limit: int = 200) -> str:
    return re.sub(r'\s+', ' ', str(v if v is not None else '')).strip()[:limit]


def validate_entry(payload: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    if not isinstance(payload, dict):
        return None, 'JSON object required'
    matchup = _clean(payload.get('matchup'))
    if not matchup:
        return None, 'matchup is required'
    action = _clean(payload.get('action')).upper()
    if action not in ACTIONS:
        return None, 'action must be one of ' + ', '.join(ACTIONS)
    factor = _clean(payload.get('factor'))
    if factor not in FACTORS:
        return None, 'factor must be one of ' + ', '.join(FACTORS)
    try:
        conviction = int(payload.get('conviction'))
    except Exception:
        return None, 'conviction must be an integer 1-5'
    if not 1 <= conviction <= 5:
        return None, 'conviction must be an integer 1-5'
    market = _clean(payload.get('market')).lower() or 'spread'
    if market not in MARKETS:
        return None, 'market must be one of ' + ', '.join(MARKETS)
    model_pick = _clean(payload.get('model_pick'))
    intuition_pick = _clean(payload.get('intuition_pick'))
    if action == 'AGREE' and not intuition_pick:
        intuition_pick = model_pick
    if action in ('AGREE', 'OVERRIDE') and not intuition_pick:
        return None, 'intuition_pick is required for AGREE and OVERRIDE'
    model_prob = payload.get('model_prob')
    if model_prob in (None, ''):
        model_prob_v: Optional[float] = None
    else:
        try:
            model_prob_v = float(str(model_prob).rstrip('%'))
        except Exception:
            return None, 'model_prob must be a number'
        if 0 < model_prob_v <= 1:
            model_prob_v *= 100
        if not 0 <= model_prob_v <= 100:
            return None, 'model_prob must be between 0 and 100'
        model_prob_v = round(model_prob_v, 1)
    now = _now()
    return {
        'id': uuid.uuid4().hex[:12],
        'logged_at': now.isoformat(),
        'matchup': matchup,
        'event_id': _clean(payload.get('event_id'), 40),
        'sport': _clean(payload.get('sport'), 30).upper(),
        'market': market,
        'model_pick': model_pick,
        'model_prob': model_prob_v,
        'intuition_pick': intuition_pick,
        'action': action,
        'conviction': conviction,
        'factor': factor,
        'note': _clean(payload.get('note'), 500),
        'grade': 'PENDING',
        'graded_at': None,
    }, None


def add_entry(payload: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    entry, err = validate_entry(payload)
    if err:
        return None, err
    with _LOCK:
        entries = load_entries()
        entries.append(entry)  # type: ignore[arg-type]
        _save_entries(entries)
    return entry, None


def grade_entry(entry_id: str, grade: Any) -> Tuple[Optional[Dict[str, Any]], Optional[str], int]:
    g = _clean(grade).upper()
    if g not in GRADES:
        return None, 'grade must be one of ' + ', '.join(GRADES), 400
    with _LOCK:
        entries = load_entries()
        for e in entries:
            if str(e.get('id')) == entry_id:
                e['grade'] = g
                e['graded_at'] = None if g == 'PENDING' else _now().isoformat()
                _save_entries(entries)
                return e, None, 200
    return None, 'entry not found', 404


def delete_entry(entry_id: str) -> bool:
    with _LOCK:
        entries = load_entries()
        kept = [e for e in entries if str(e.get('id')) != entry_id]
        if len(kept) == len(entries):
            return False
        _save_entries(kept)
        return True


# ------------------------------------------------------------------ stats
def screenshot_status() -> Dict[str, Any]:
    d = ingest_dir()
    files: List[str] = []
    if d.is_dir():
        files = sorted(p.name for p in d.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS)
    parsed = sorted(p.name for p in d.iterdir() if p.is_file() and p.suffix.lower() in ('.csv', '.json')) if d.is_dir() else []
    return {
        'ingestion_folder': INGEST_DIR_REL,
        'folder_exists': d.is_dir(),
        'screenshot_count': len(files),
        'screenshots': files[:200],
        'parsed_files': parsed,
        'discovery_notes': DISCOVERY_NOTES,
    }


def _wl(entries: List[Dict[str, Any]]) -> Dict[str, int]:
    return {k.lower(): sum(1 for e in entries if e.get('grade') == k) for k in ('WIN', 'LOSS', 'PUSH')}


def summary(entries: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_action = {a: [e for e in entries if e.get('action') == a] for a in ACTIONS}
    graded = [e for e in entries if e.get('grade') in ('WIN', 'LOSS', 'PUSH')]
    factors: Dict[str, int] = {}
    for e in entries:
        f = str(e.get('factor') or '')
        factors[f] = factors.get(f, 0) + 1
    return {
        'logged': len(entries),
        'agreements': len(by_action['AGREE']),
        'overrides': len(by_action['OVERRIDE']),
        'passes': len(by_action['PASS']),
        'graded': len(graded),
        'pending': sum(1 for e in entries if e.get('grade', 'PENDING') == 'PENDING'),
        'record': _wl(entries),
        'agree_record': _wl(by_action['AGREE']),
        'override_record': _wl(by_action['OVERRIDE']),
        'factors': factors,
    }


def board_games() -> Dict[str, Any]:
    try:
        from qiso.versus import lined_games
        d = lined_games()
        games = [{k: g.get(k) for k in ('id', 'sport', 'date', 'start', 'away', 'home', 'game', 'qiso_pick',
                                         'qiso_prob', 'other', 'qiso_line', 'other_line')} for g in d.get('games', [])]
        return {'slate': d.get('slate', ''), 'games': games, 'source': 'latest reports/daily/picks/picks-v2-*.csv'}
    except Exception as exc:
        return {'slate': '', 'games': [], 'source': f'unavailable ({type(exc).__name__})'}


def api_payload() -> Dict[str, Any]:
    entries = load_entries()
    return {
        'summary': summary(entries),
        'screenshots': screenshot_status(),
        'seed': seed_profile(),
        'kalshi_video_combos': kalshi_video_profile(),
        'head_to_head': head_to_head(entries),
        'intuition_picks': intuition_picks(),
        'pattern_breakdown': pattern_breakdown(),
        'entries': sorted(entries, key=lambda e: str(e.get('logged_at') or ''), reverse=True),
        'board': board_games(),
        'options': {'actions': list(ACTIONS), 'factors': list(FACTORS), 'markets': list(MARKETS), 'grades': list(GRADES)},
        'log_file': 'data/human_intuition.json',
        'isolated_from_tuning_v2': True,
    }


# ------------------------------------------------------------------ seed slips (Peter's 20 bet-slip screenshots)
SEED_REL = 'data/intuition_seed_slips.json'
SPORT_ORDER = ('NFL', 'NBA', 'CFB', 'CBB', 'MLB', 'Soccer', 'KHL', 'Turkey TBL')
CATEGORY_ORDER = ('Multi-leg Parlay', 'Live In-Game', 'Straight Under')


def seed_path() -> Path:
    return Path(os.environ.get('QISO_INTUITION_SEED') or (ROOT / 'data' / 'intuition_seed_slips.json'))


def load_seed() -> Dict[str, Any]:
    p = seed_path()
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _american(v: Any) -> Optional[int]:
    try:
        return int(str(v).replace('+', '').strip()) if str(v).strip().upper() != 'EV' else 100
    except Exception:
        return None


def seed_profile() -> Dict[str, Any]:
    """Counts computed from data/intuition_seed_slips.json; nothing hardcoded."""
    seed = load_seed()
    tickets = [t for t in seed.get('tickets', []) if isinstance(t, dict)]
    legs = [dict(l, ticket=t.get('ticket_id'), category=t.get('category')) for t in tickets for l in t.get('legs', [])]
    sports: Dict[str, Dict[str, int]] = {}
    for sp in SPORT_ORDER:
        sports[sp] = {'legs': 0, 'tickets': 0}
    for l in legs:
        sports.setdefault(str(l.get('sport')), {'legs': 0, 'tickets': 0})['legs'] += 1
    for t in tickets:
        for sp in t.get('sports', []):
            sports.setdefault(sp, {'legs': 0, 'tickets': 0})['tickets'] += 1
    cats = {c: sum(1 for t in tickets if t.get('category') == c) for c in CATEGORY_ORDER}
    for t in tickets:
        cats.setdefault(str(t.get('category')), 0)

    def plus(l):
        a = _american(l.get('odds'))
        return a is not None and a > 0

    nfl_ml = [l for l in legs if l.get('sport') == 'NFL' and 'Moneyline' in str(l.get('market'))]
    nfl_spread = [l for l in legs if l.get('sport') == 'NFL' and l.get('market') == 'Spread']
    dogs = [l for l in nfl_spread if re.search(r'\s\+\d', str(l.get('pick', '')))]
    parlays = [t for t in tickets if t.get('category') == 'Multi-leg Parlay']
    big = [t for t in parlays if re.search(r'\(([6-9]|\d{2,}) ', str(t.get('bet_type', '')))]
    status = {'won': 0, 'pending_or_accepted': 0, 'other': 0}
    for t in tickets:
        st = str(t.get('status_at_capture', ''))
        if st.startswith('Won'):
            status['won'] += 1
        elif st.startswith(('Pending', 'Wager accepted', 'Confirm', 'Placed')):
            status['pending_or_accepted'] += 1
        else:
            status['other'] += 1
    return {
        'seed_file': SEED_REL,
        'seed_loaded': bool(seed),
        'screenshots_ingested': int(seed.get('screenshots_ingested') or 0),
        'deduplicated_tickets': len(tickets),
        'parsed_legs': len(legs),
        'partial_tickets': [t.get('ticket_id') for t in tickets if t.get('partial')],
        'sports': sports,
        'bet_types': cats,
        'status_at_capture': status,
        'tendencies': {
            'nfl_moneyline_legs': len(nfl_ml),
            'nfl_moneyline_plus_money': sum(1 for l in nfl_ml if plus(l)),
            'nfl_spread_legs': len(nfl_spread),
            'nfl_spread_dogs': len(dogs),
            'parlays': len(parlays),
            'parlays_6plus_legs': len(big),
            'max_parlay_legs': max([int(m.group(1)) for t in parlays for m in [re.search(r'\((\d+) ', str(t.get('bet_type', '')))] if m] or [0]),
            'straight_plus_money_unders': sum(1 for t in tickets if t.get('category') == 'Straight Under' and all(plus(l) for l in t.get('legs', []))),
            'live_tickets': cats.get('Live In-Game', 0),
        },
        'duplicate_snapshots': seed.get('duplicate_snapshots', []),
        'uncounted_fragments': seed.get('uncounted_fragments', []),
        'caveat': seed.get('caveat', ''),
        'tickets': tickets,
    }


def _money(v: Any) -> str:
    if v is None:
        return '—'
    try:
        f = float(v)
    except Exception:
        return _e(v)
    return ('$' + (f'{f:,.0f}' if f == int(f) else f'{f:,.2f}'))


def render_seed_section() -> str:
    sp = seed_profile()
    if not sp['seed_loaded']:
        return '<p class="hi-muted">No seed slip file found at <code>data/intuition_seed_slips.json</code>.</p>'
    ss = screenshot_status()
    seed_n = int(sp.get("screenshots_ingested") or 0)
    shown = ss["screenshot_count"] or seed_n
    where = INGEST_DIR_REL if ss["screenshot_count"] else SEED_REL
    head = (f'<p id="hi-seed-count"><b>{shown} screenshots ingested</b> from <code>{where}</code>, '
            f'spanning <b>{sp["deduplicated_tickets"]} deduplicated tickets</b> and <b>{sp["parsed_legs"]} parsed legs</b> '
            f'in <code>{SEED_REL}</code>.</p>')
    dup = '; '.join(f'Tx {_e(d.get("transaction"))} appears in screenshots ' + ' &amp; '.join(f'#{n}' for n in d.get('screenshots', []))
                    for d in sp['duplicate_snapshots'])
    caveat = f'<p class="hi-warn"><b>Sample only:</b> {_e(sp["caveat"])}</p>'
    st = sp['status_at_capture']
    status_line = (f'<p class="hi-muted">Status at capture: {st["won"]} tickets marked Won, {st["pending_or_accepted"]} pending / accepted / confirm, '
                   f'{st["other"]} not visible or partial. Duplicate snapshots merged: {dup}.</p>')
    frag = ''.join(f'<li class="hi-muted">{_e(x)}</li>' for x in sp['uncounted_fragments'])
    part = ''.join(f'<li class="hi-muted">{_e(x)} is partial: 7-team parlay with only 5 legs visible.</li>' for x in sp['partial_tickets'])

    sport_rows = ''.join(f'<tr><td>{_e(k)}</td><td>{v["tickets"]}</td><td>{v["legs"]}</td></tr>' for k, v in sp['sports'].items())
    bt_rows = ''.join(f'<tr><td>{_e(k)}</td><td>{v}</td></tr>' for k, v in sp['bet_types'].items())
    td = sp['tendencies']
    tend = f"""<ul class="hi-tend">
<li><b>Plus-money NFL underdogs:</b> {td['nfl_moneyline_plus_money']} of {td['nfl_moneyline_legs']} NFL moneyline legs are plus-money, and {td['nfl_spread_dogs']} of {td['nfl_spread_legs']} NFL spread legs are dogs.</li>
<li><b>Live-bet momentum reads:</b> {td['live_tickets']} live in-game tickets, including BAL Ravens ML +925 and +320 in IND @ BAL (both Won) and live scoring props in the same game.</li>
<li><b>Plus-money niche Unders:</b> {td['straight_plus_money_unders']} straight bets are plus-money period or team-total Unders (2nd-half Under 0.5 +155, iLab team total Under 69.5 +270, 3rd-period Under 0.5 +264).</li>
<li><b>High-leg parlays:</b> {td['parlays']} multi-leg parlays, {td['parlays_6plus_legs']} of them with 6 or more legs (largest {td['max_parlay_legs']} legs), with payouts up to $3,000 on $50.</li>
<li><b>How the Kalshi guardrail complements this:</b> the parlay expected-loss guardrail flags when adding legs eats the hit rate, which is exactly where high-leg intuition parlays are most exposed. It is display-only here and unchanged.</li>
</ul>"""

    rows = []
    for t in sp['tickets']:
        legs = '<br>'.join(
            _e(l.get('pick')) + (f' ({_e(l.get("odds"))})' if l.get('odds') else '')
            + (f' <span class="hi-muted">[{_e(l.get("sport"))}]</span>' if len(t.get('sports', [])) > 1 else '')
            + (f' <span class="hi-pill {_e(str(l.get("status_at_capture", "")).upper())}">{_e(l.get("status_at_capture"))}</span>' if l.get('status_at_capture') else '')
            + (f' <span class="hi-muted">{_e(l.get("score_at_capture"))}</span>' if l.get('score_at_capture') else '')
            for l in t.get('legs', []))
        shots = ', '.join('# ' + f.split('_')[1] for f in t.get('screenshots', []))
        rw = f'{_money(t.get("risk"))} / {_money(t.get("to_win"))}'
        rows.append(f'<tr><td>{_e(t.get("ticket_id"))}<br><span class="hi-muted">shots {shots}</span></td>'
                    f'<td>{_e(t.get("date") or "not shown")}</td><td>{_e(t.get("bet_type"))}</td><td>{_e(", ".join(t.get("sports", [])))}</td>'
                    f'<td>{legs}</td><td>{rw}</td><td>{_e(t.get("status_at_capture"))}</td></tr>')
    table = ('<div class="hi-scroll"><table class="hi-table" id="hi-seed-table"><thead><tr><th>Ticket</th><th>Date</th><th>Type</th><th>Sport</th>'
             '<th>Legs</th><th>Risk / To win</th><th>Status at capture</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>')
    return f"""
  <div id="hi-seed">
  {head}
  {caveat}
  {status_line}
  <ul>{frag}{part}</ul>
  <div class="hi-grid">
    <div><h3 class="hi-sub">By sport</h3><table class="hi-table"><thead><tr><th>Sport</th><th>Tickets</th><th>Legs</th></tr></thead><tbody>{sport_rows}</tbody></table></div>
    <div><h3 class="hi-sub">By bet type</h3><table class="hi-table"><thead><tr><th>Bet type</th><th>Tickets</th></tr></thead><tbody>{bt_rows}</tbody></table></div>
  </div>
  <h3 class="hi-sub">Intuition tendencies in the seed slips</h3>
  {tend}
  <h3 class="hi-sub">Parsed seed tickets ({sp['deduplicated_tickets']})</h3>
  {table}
  </div>"""



# ------------------------------------------------------------------ Kalshi video combos, H2H, today's intuition-style picks
MARKET_ODDS_REL = 'data/opening_line_snapshots.json'
PICKS_LABEL = 'Intuition-Profile Signal (Research Only — Separate from QISO Live Math)'


def kalshi_video_profile() -> Dict[str, Any]:
    block = load_seed().get('kalshi_video_combos') or {}
    return block if isinstance(block, dict) else {}


def head_to_head(entries: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Live H2H from graded OVERRIDE log rows only. An override WIN is a Human Intuition win; an override LOSS is a QISO win."""
    entries = load_entries() if entries is None else entries
    ov = [e for e in entries if e.get('action') == 'OVERRIDE' and e.get('grade') in ('WIN', 'LOSS', 'PUSH')]
    hi = sum(1 for e in ov if e.get('grade') == 'WIN')
    qiso = sum(1 for e in ov if e.get('grade') == 'LOSS')
    push = sum(1 for e in ov if e.get('grade') == 'PUSH')
    pending = sum(1 for e in entries if e.get('action') == 'OVERRIDE' and e.get('grade', 'PENDING') == 'PENDING')
    return {
        'live': {
            'graded_overrides': len(ov),
            'human_intuition_wins': hi,
            'qiso_math_wins': qiso,
            'pushes': push,
            'pending_overrides': pending,
            'label': f'Human Intuition {hi}–{qiso} | QISO Math {qiso}–{hi}',
            'basis': 'Graded OVERRIDE entries in the live /intuition log. Override WIN = Human Intuition win; override LOSS = QISO Math win.',
        },
        'historical_mir': {
            'label': 'Test #1 — Raiders vs. Browns: Human Intuition 1–0 | AI Math 0–1',
            'human_intuition': '1–0',
            'ai_math': '0–1',
        },
    }


def _num(v: Any) -> Optional[float]:
    try:
        if v is None or str(v).strip() == '':
            return None
        return float(v)
    except Exception:
        return None


def _fmt_ml(v: Any) -> str:
    n = _num(v)
    if n is None:
        return 'n/a'
    i = int(round(n))
    return f'+{i}' if i > 0 else str(i)


def _fmt_spread(v: float) -> str:
    if abs(v) < 1e-9:
        return 'PK'
    return f'{v:+g}'


def _market_odds() -> Dict[str, Dict[str, Any]]:
    p = ROOT / 'data' / 'opening_line_snapshots.json'
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
    except Exception:
        return {}
    games = data.get('games') if isinstance(data, dict) else None
    if not isinstance(games, dict):
        return {}
    out = {}
    for g in games.values():
        if isinstance(g, dict) and g.get('event_id'):
            out[str(g['event_id'])] = g
    return out


def _slate_rows() -> Dict[str, Dict[str, str]]:
    try:
        from qiso import tools_pages as T
        df = T._latest_picks()
    except Exception:
        return {}
    if df is None:
        return {}
    out = {}
    for _, r in df.iterrows():
        eid = str(r.get('event_id') or '')
        if eid:
            out[eid] = {k: ('' if r.get(k) is None else str(r.get(k))) for k in r.index}
    return out


def intuition_picks(limit: int = 10) -> Dict[str, Any]:
    """Deterministic research signals from today's lined slate + archive pattern counts. Does not touch tuning_v2."""
    td = seed_profile().get('tendencies') or {}
    nfl_ml_plus = int(td.get('nfl_moneyline_plus_money') or 0)
    nfl_ml = int(td.get('nfl_moneyline_legs') or 0)
    nfl_sp_dogs = int(td.get('nfl_spread_dogs') or 0)
    nfl_sp = int(td.get('nfl_spread_legs') or 0)
    unders_n = int(td.get('straight_plus_money_unders') or 0)
    board = board_games()
    rows = _slate_rows()
    odds = _market_odds()
    cands: List[Dict[str, Any]] = []

    for g in board.get('games', []):
        eid = str(g.get('id') or '')
        row = rows.get(eid, {})
        snap = odds.get(eid, {})
        sport = str(g.get('sport') or '').upper()
        hs = _num(row.get('market_home_spread'))
        ml_away = _num(snap.get('latest_ml_away'))
        ml_home = _num(snap.get('latest_ml_home'))
        total = _num(row.get('market_total'))
        model_total = _num(row.get('model_total'))
        ou = str(row.get('over_under_pick') or '')
        qiso_pick = str(g.get('qiso_pick') or '')
        away, home = str(g.get('away') or ''), str(g.get('home') or '')

        dog = None
        if ml_away is not None and ml_home is not None and sport != 'SOCCER':
            if ml_away > 0 and ml_home <= 0:
                dog = ('away', away, ml_away, None if hs is None else -hs)
            elif ml_home > 0 and ml_away <= 0:
                dog = ('home', home, ml_home, hs)

        line_bits = []
        if hs is not None:
            line_bits.append(f'{away} {_fmt_spread(-hs)} / {home} {_fmt_spread(hs)}')
        if ml_away is not None or ml_home is not None:
            line_bits.append(f'ML {away} {_fmt_ml(ml_away)} / {home} {_fmt_ml(ml_home)}')
        if total is not None:
            line_bits.append(f'Total {total:g}')
        line_txt = ' · '.join(line_bits) if line_bits else 'Line unavailable'

        if dog:
            side, team, price, dog_spread = dog
            spread_dog = dog_spread is not None and dog_spread > 0
            football = sport in ('NFL', 'CFB')
            agrees = team == qiso_pick
            if sport == 'NFL':
                pattern = 'Plus-Money NFL/Football Underdog'
                fit = 100 + (5 if spread_dog else 0)
                reason = (f'{team} is the plus-money moneyline underdog at {_fmt_ml(price)}. '
                          f'In the verified slip archive, {nfl_ml_plus} of {nfl_ml} NFL moneyline legs were plus-money, '
                          f'and {nfl_sp_dogs} of {nfl_sp} NFL spread legs were dogs.')
                if spread_dog:
                    reason += f' The slate spread also has {team} as a dog ({_fmt_spread(dog_spread)}).'
            elif sport == 'CFB':
                pattern = 'Plus-Money NFL/Football Underdog'
                fit = 82 + (4 if spread_dog else 0)
                reason = (f'{team} is a plus-money college-football moneyline underdog at {_fmt_ml(price)}. '
                          f'The archive football tendency is NFL-specific ({nfl_ml_plus} of {nfl_ml} NFL moneyline legs plus-money; '
                          f'{nfl_sp_dogs} of {nfl_sp} NFL spread legs dogs), applied here as a football underdog look.')
            else:
                pattern = 'Plus-Money / Live Dog Value'
                fit = 64 + (6 if not agrees else 0)
                reason = (f'{team} is a plus-money {sport} moneyline underdog at {_fmt_ml(price)}. '
                          f'This matches the archive plus-money underdog tendency outside the NFL counts'
                          + ('; QISO math is on the other side.' if not agrees else '; QISO math is on the same side.'))
            if ou.startswith('Under') and total is not None:
                reason += f' QISO also lists this game as {ou} on total {total:g}.'
            cands.append({
                'event_id': eid, 'sport': sport, 'matchup': g.get('game'), 'start': g.get('start'),
                'pattern': pattern, 'fit': fit, 'market': 'moneyline',
                'line': line_txt,
                'intuition_pick': f'{team} ML {_fmt_ml(price)}',
                'qiso_pick': g.get('qiso_line') or qiso_pick,
                'qiso_prob': g.get('qiso_prob'),
                'badge': 'AGREES WITH QISO' if agrees else 'OVERRIDES QISO',
                'action': 'AGREE' if agrees else 'OVERRIDE',
                'reason': reason,
                'odds_source': MARKET_ODDS_REL if snap else None,
                'ml_observed': snap.get('latest_seen_utc'),
                'odds': price,
                'pick_team': team,
                'game_date': _game_date(g.get('start')),
            })

        under_supported = total is not None and (ou.startswith('Under') or (model_total is not None and model_total < total))
        if under_supported:
            qiso_under = ou.startswith('Under')
            fit = 72 if 'clear' in ou.lower() and qiso_under else 58
            reason = (f'Today\'s total is {total:g}'
                      + (f' and QISO model total is {model_total:g}' if model_total is not None else '')
                      + (f' ({ou})' if ou else '')
                      + f'. The archive has {unders_n} straight plus-money Under tickets (period or team-total Unders). '
                      'Under price is not on the loaded slate, so no Under odds are shown.')
            cands.append({
                'event_id': eid, 'sport': sport, 'matchup': g.get('game'), 'start': g.get('start'),
                'pattern': 'Under Spot', 'fit': fit, 'market': 'total',
                'line': line_txt,
                'intuition_pick': f'Under {total:g}',
                'qiso_pick': ou or 'no totals pick',
                'qiso_prob': None,
                'badge': 'AGREES WITH QISO' if qiso_under else 'OVERRIDES QISO',
                'action': 'AGREE' if qiso_under else 'OVERRIDE',
                'reason': reason,
                'odds_source': None,
                'ml_observed': None,
                'odds': None,
                'total_line': total,
                'game_date': _game_date(g.get('start')),
            })

    # One row per game: keep the highest-fit pattern, then reserve room so all three patterns can appear.
    best: Dict[str, Dict[str, Any]] = {}
    for c in cands:
        key = c['event_id'] or str(c['matchup'])
        prev = best.get(key)
        if prev is None or (c['fit'], c['pattern']) > (prev['fit'], prev['pattern']):
            best[key] = c
    pool = list(best.values())
    pool.sort(key=lambda c: (-c['fit'], str(c.get('start') or ''), str(c.get('matchup') or '')))

    chosen: List[Dict[str, Any]] = []
    used = set()

    def take(pred, n):
        got = 0
        for c in pool:
            if got >= n or len(chosen) >= limit:
                break
            key = c['event_id'] or c['matchup']
            if key in used or not pred(c):
                continue
            chosen.append(c)
            used.add(key)
            got += 1

    take(lambda c: c['pattern'] == 'Plus-Money NFL/Football Underdog' and c['sport'] == 'NFL', 5)
    take(lambda c: c['pattern'] == 'Plus-Money NFL/Football Underdog' and c['sport'] == 'CFB', 2)
    take(lambda c: c['pattern'] == 'Under Spot', 2)
    take(lambda c: c['pattern'] == 'Plus-Money / Live Dog Value', 2)
    take(lambda c: True, limit)
    chosen.sort(key=lambda c: (-c['fit'], str(c.get('start') or ''), str(c.get('matchup') or '')))
    chosen = chosen[:limit]
    return {
        'label': PICKS_LABEL,
        'slate': board.get('slate', ''),
        'lined_games_scanned': len(board.get('games', [])),
        'count': len(chosen),
        'odds_note': 'Spreads and totals come from the latest picks file used by the live board. Moneyline prices come from latest_ml_* in data/opening_line_snapshots.json when that game is present. Missing prices are left blank; none are invented.',
        'patterns': {
            'nfl_moneyline_plus_money': nfl_ml_plus,
            'nfl_moneyline_legs': nfl_ml,
            'nfl_spread_dogs': nfl_sp_dogs,
            'nfl_spread_legs': nfl_sp,
            'straight_plus_money_unders': unders_n,
        },
        'picks': chosen,
        'isolated_from_tuning_v2': True,
    }


def render_kalshi_video_section() -> str:
    k = kalshi_video_profile()
    if not k:
        return ''
    rows = []
    for c in k.get('combos', []):
        cost = _money(c.get('cost')) if c.get('cost') is not None else 'not labeled'
        payout = _money(c.get('payout')) if c.get('payout') is not None else 'not labeled'
        lv = ''
        if c.get('list_value') is not None or c.get('list_pnl') is not None:
            lv = f'{_money(c.get("list_value"))} / {_money(c.get("list_pnl"))}'
        rows.append(
            f'<tr><td>{_e(c.get("id"))}</td><td>{_e(c.get("markets"))}</td><td>{_e(", ".join(c.get("categories") or []))}</td>'
            f'<td>{lv or "—"}</td><td>{cost}</td><td>{payout}</td><td>{_e(c.get("result"))}</td>'
            f'<td class="hi-muted">{_e(c.get("notes"))}</td></tr>')
    return f'''
  <div id="hi-kalshi-video">
  <h3 class="hi-sub">Kalshi Market Combos (Video Archive)</h3>
  <p><b>{_e(k.get("deduplicated_combos"))} deduplicated market combos</b> read from {_e(k.get("source"))}.
  Market count ranges from {_e(k.get("min_markets"))} to {_e(k.get("max_markets"))}.
  Wins: <b>{_e(k.get("wins"))}</b>. Closed at $0 payout: <b>{_e(k.get("losses_payout_zero"))}</b>.
  Other displayed results: <b>{_e(k.get("other_results"))}</b>.</p>
  <p class="hi-muted">{_e(k.get("known_cost_note"))} Labeled costs that were readable: {_money(k.get("known_cost_total"))} across {len(k.get("known_costs") or [])} combos.</p>
  <div class="hi-scroll"><table class="hi-table" id="hi-kalshi-table"><thead><tr>
  <th>Combo</th><th>Markets</th><th>Categories seen</th><th>List value / P&amp;L</th><th>Cost</th><th>Payout</th><th>Result</th><th>Notes</th>
  </tr></thead><tbody>{''.join(rows)}</tbody></table></div>
  </div>'''


def render_h2h_section() -> str:
    h = head_to_head()
    live = h['live']
    mir = h['historical_mir']
    return f'''
<section class="hi-card" id="hi-h2h">
  <h2>Human Intuition vs. QISO / AI Math</h2>
  <div class="hi-grid">
    <div>
      <h3 class="hi-sub">Live QISO Head-to-Head</h3>
      <p id="hi-h2h-live"><b>{_e(live["label"])}</b></p>
      <p class="hi-muted">{_e(live["basis"])} Graded overrides: {live["graded_overrides"]}. Pending overrides: {live["pending_overrides"]}. Pushes: {live["pushes"]}.</p>
    </div>
    <div>
      <h3 class="hi-sub">Historical MIR Benchmark</h3>
      <p id="hi-h2h-mir"><b>{_e(mir["label"])}</b></p>
    </div>
  </div>
</section>'''


def render_picks_section() -> str:
    data = intuition_picks()
    cards = []
    for i, p in enumerate(data['picks']):
        badge_cls = 'AGREE' if p['badge'].startswith('AGREES') else 'OVERRIDE'
        payload = html.escape(json.dumps({
            'matchup': p.get('matchup'), 'sport': p.get('sport'), 'market': p.get('market'),
            'model_pick': p.get('qiso_pick'), 'model_prob': p.get('qiso_prob'),
            'intuition_pick': p.get('intuition_pick'), 'action': p.get('action'),
            'event_id': p.get('event_id'), 'note': p.get('reason'),
        }), quote=True)
        cards.append(f'''<article class="hi-pick" data-pick="{i}">
  <label class="hi-check"><input type="checkbox" class="hi-combo-leg" value="{_e(p.get('event_id'))}"> Include in combo</label>
  <div class="hi-kicker">{_e(p["sport"])} · {_e(p.get("start") or "")} · {_e(p["pattern"])}</div>
  <h3>{_e(p["matchup"])}</h3>
  <p class="hi-muted">{_e(p["line"])}</p>
  <div class="hi-vs">
    <div><span>Intuition-Style Pick</span><b>{_e(p["intuition_pick"])}</b></div>
    <div><span>QISO Math Pick</span><b>{_e(p["qiso_pick"])}</b></div>
  </div>
  <p><span class="hi-pill {badge_cls}">{_e(p["badge"])}</span> <span class="hi-muted">fit {p["fit"]}</span></p>
  <p>{_e(p["reason"])}</p>
  <button type="button" class="hi-btn small hi-load" data-prefill="{payload}">Load into Logger</button>
</article>''')
    body = ''.join(cards) if cards else '<p class="hi-muted">No lined games on the loaded slate matched an archive pattern.</p>'
    return f'''
<section class="hi-card" id="hi-today-picks">
  <h2>Today's Intuition-Style Picks</h2>
  <p class="hi-warn"><b>{_e(PICKS_LABEL)}</b></p>
  <p class="hi-muted">Scanned {data["lined_games_scanned"]} lined games on the { _e(data["slate"] or "latest") } board. Showing {data["count"]}, sorted by pattern fit. {_e(data["odds_note"])}</p>
  <div class="hi-picks">{body}</div>
  {render_combo_panel()}
</section>'''




# ------------------------------------------------------------------ v2: combo guardrail, auto-grade, backup, pattern breakdown
PATTERN_ROWS = (
    ('nfl_dog', 'Plus-money NFL dog'),
    ('cfb_dog', 'Plus-money CFB dog'),
    ('under', 'Under spot'),
    ('other_dog', 'Other dog'),
    ('manual', 'Manual override'),
)
SCORE_DIRS = ('data/espn_cache', 'data/espn_recent', 'data/qiso_history')


def pattern_key(entry: Dict[str, Any]) -> str:
    stored = str(entry.get('pattern_key') or '')
    if stored in {k for k, _ in PATTERN_ROWS}:
        return stored
    pat = str(entry.get('pattern') or '')
    sport = str(entry.get('sport') or '').upper()
    if pat == 'Under Spot' or str(entry.get('market')) == 'total':
        return 'under'
    if pat == 'Plus-Money NFL/Football Underdog':
        return 'cfb_dog' if sport == 'CFB' else 'nfl_dog'
    if pat == 'Plus-Money / Live Dog Value':
        return 'other_dog'
    return 'manual'


def _game_date(start: Any) -> str:
    s = str(start or '')
    return s[:10]


def combo_guardrail(event_ids: Any) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Read-only reuse of qiso.kalshi_gates.expected_loss_guardrail on selected intuition-style picks."""
    from qiso import kalshi_gates as KG
    if not isinstance(event_ids, list):
        return None, 'event_ids must be a list'
    ids = []
    for x in event_ids:
        s = str(x).strip()
        if s and s not in ids:
            ids.append(s)
    if not 2 <= len(ids) <= 8:
        return None, 'select between 2 and 8 intuition-style picks'
    picks = {str(p.get('event_id')): p for p in intuition_picks(limit=40).get('picks', [])}
    # allow any scanned candidate? surfaced picks only, which is what the page shows.
    legs = []
    skipped = []
    used = []
    for eid in ids:
        p = picks.get(eid)
        if not p:
            skipped.append({'event_id': eid, 'reason': 'not on today\'s intuition-style picks'})
            continue
        odds = p.get('odds')
        if p.get('market') != 'moneyline' or odds is None:
            skipped.append({'event_id': eid, 'matchup': p.get('matchup'), 'pick': p.get('intuition_pick'),
                            'reason': 'no live odds on the loaded slate for this pick'})
            continue
        legs.append({'event_id': eid, 'pick': p.get('intuition_pick'), 'matchup': p.get('matchup'), 'odds': odds})
        used.append(eid)
    guard = KG.expected_loss_guardrail(legs)
    if len(legs) < 2:
        status = 'amber'
        status_label = 'AMBER — fewer than 2 selected picks have live odds, so the combo cannot be priced'
    elif guard.get('passes'):
        status = 'green'
        status_label = 'GREEN — within the Kalshi expected-loss cap'
    elif guard.get('within_expected_loss_cap') is False or guard.get('over_soft_leg_cap') or not guard.get('one_leg_per_game'):
        status = 'red'
        status_label = 'RED — outside the Kalshi expected-loss guardrail'
    else:
        status = 'amber'
        status_label = 'AMBER — guardrail incomplete'
    if skipped and status == 'green':
        status = 'amber'
        status_label = 'AMBER — priced legs are within the cap, but some selected legs had no odds and were skipped'
    kv = kalshi_video_profile()
    seed_t = seed_profile().get('tendencies') or {}
    return {
        'ok': True,
        'selected': ids,
        'priced_legs': len(legs),
        'skipped': skipped,
        'combined_implied_probability': guard.get('combined_probability'),
        'expected_losses': guard.get('expected_losses'),
        'max_expected_losses': guard.get('max_expected_losses'),
        'status': status,
        'status_label': status_label,
        'guardrail': guard,
        'rule': guard.get('rule'),
        'history_note': (
            f"Archive context: {seed_t.get('parlays_6plus_legs', 0)} of {seed_t.get('parlays', 0)} slip parlays had 6 or more legs"
            f" (largest {seed_t.get('max_parlay_legs', 0)}). Kalshi video archive: {kv.get('deduplicated_combos', 0)} combos"
            f" from {kv.get('min_markets', '?')} to {kv.get('max_markets', '?')} markets, {kv.get('wins', 0)} wins."
        ),
        'odds_note': 'Implied probability uses the live American moneyline on each priced leg, including vig. Legs without odds are skipped, not estimated.',
        'isolated_from_tuning_v2': True,
    }, None


def log_top_picks(event_ids: Any = None) -> Dict[str, Any]:
    picks = intuition_picks().get('picks', [])
    if isinstance(event_ids, list) and event_ids:
        want = {str(x) for x in event_ids}
        picks = [p for p in picks if str(p.get('event_id')) in want]
    added, skipped = [], []
    with _LOCK:
        entries = load_entries()
        seen = {(str(e.get('event_id') or ''), str(e.get('game_date') or ''), str(e.get('matchup') or '')) for e in entries}
        seen_match = {(str(e.get('matchup') or ''), str(e.get('game_date') or '')) for e in entries if e.get('game_date')}
        for p in picks:
            gd = _game_date(p.get('start'))
            key_id = (str(p.get('event_id') or ''), gd, str(p.get('matchup') or ''))
            key_m = (str(p.get('matchup') or ''), gd)
            if key_id in seen or key_m in seen_match:
                skipped.append({'event_id': p.get('event_id'), 'matchup': p.get('matchup'), 'reason': 'already logged for this game and date'})
                continue
            payload = {
                'matchup': p.get('matchup'), 'sport': p.get('sport'), 'market': p.get('market'),
                'model_pick': p.get('qiso_pick'), 'model_prob': p.get('qiso_prob'),
                'intuition_pick': p.get('intuition_pick'), 'action': p.get('action') or 'OVERRIDE',
                'conviction': 3, 'factor': 'Line/Market Feel',
                'note': ('Intuition-style pick: ' + str(p.get('pattern') or '') + '. ' + str(p.get('reason') or ''))[:500],
                'event_id': p.get('event_id'),
            }
            entry, err = validate_entry(payload)
            if err or entry is None:
                skipped.append({'event_id': p.get('event_id'), 'matchup': p.get('matchup'), 'reason': err or 'invalid'})
                continue
            entry['game_date'] = gd
            entry['pattern'] = p.get('pattern')
            entry['pattern_key'] = pattern_key({'pattern': p.get('pattern'), 'sport': p.get('sport'), 'market': p.get('market')})
            entry['source'] = 'intuition_picks'
            entry['odds'] = p.get('odds')
            entry['line'] = p.get('line')
            entries.append(entry)
            seen.add(key_id)
            seen_match.add(key_m)
            added.append(entry)
        if added:
            _save_entries(entries)
    return {'ok': True, 'added': len(added), 'skipped': len(skipped), 'entries': added, 'skipped_detail': skipped}


def _score_index() -> Dict[str, Dict[str, Any]]:
    import csv
    override = os.environ.get('QISO_INTUITION_SCORES')
    files: List[Path] = []
    if override:
        p = Path(override)
        files = sorted(p.glob('*.csv')) if p.is_dir() else ([p] if p.is_file() else [])
    else:
        for d in SCORE_DIRS:
            files.extend(sorted((ROOT / d).glob('*.csv')))
    out: Dict[str, Dict[str, Any]] = {}
    by_name: Dict[str, Dict[str, Any]] = {}
    for f in files:
        try:
            with f.open(newline='', encoding='utf-8') as fh:
                for row in csv.DictReader(fh):
                    hs, aws = _num(row.get('home_score')), _num(row.get('away_score'))
                    if hs is None or aws is None:
                        continue
                    rec = {
                        'event_id': str(row.get('event_id') or ''),
                        'home': str(row.get('home_name') or ''),
                        'away': str(row.get('away_name') or ''),
                        'home_score': hs, 'away_score': aws,
                        'date': str(row.get('date') or ''),
                        'source': str(f.relative_to(ROOT)) if str(f).startswith(str(ROOT)) else str(f),
                    }
                    if rec['event_id']:
                        out[rec['event_id']] = rec
                    if rec['away'] and rec['home']:
                        by_name[f"{rec['away']} @ {rec['home']}".lower()] = rec
        except Exception:
            continue
    out['__by_name__'] = by_name  # type: ignore[assignment]
    return out


def _find_score(entry: Dict[str, Any], index: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    eid = str(entry.get('event_id') or '')
    if eid and eid in index and eid != '__by_name__':
        return index[eid]
    names = index.get('__by_name__') or {}
    return names.get(str(entry.get('matchup') or '').strip().lower())


def _team_side(pick: str, score: Dict[str, Any]) -> Optional[str]:
    text = str(pick or '').lower()
    home, away = str(score.get('home') or '').lower(), str(score.get('away') or '').lower()
    if home and home in text:
        return 'home'
    if away and away in text:
        return 'away'
    # last token nickname
    for side, name in (('home', home), ('away', away)):
        nick = name.split()[-1] if name else ''
        if nick and len(nick) > 3 and nick in text:
            return side
    return None


def _grade_pick(pick: str, market: str, score: Dict[str, Any], line_text: str = '') -> Optional[str]:
    hs, aws = float(score['home_score']), float(score['away_score'])
    market = (market or '').lower()
    pl = str(pick or '')
    if market == 'total' or pl.lower().startswith(('under', 'over')):
        m = re.search(r'(\d+(?:\.\d+)?)', pl)
        if not m:
            return None
        total_line = float(m.group(1))
        total = hs + aws
        if abs(total - total_line) < 1e-9:
            return 'PUSH'
        went_under = total < total_line
        if pl.lower().startswith('under'):
            return 'WIN' if went_under else 'LOSS'
        if pl.lower().startswith('over'):
            return 'WIN' if not went_under else 'LOSS'
        return None
    side = _team_side(pl, score)
    if side is None:
        return None
    if market == 'spread' or re.search(r'[+-]\d', pl):
        m = re.search(r'([+-]\d+(?:\.\d+)?)\s*$', pl.strip())
        if m and market != 'moneyline':
            spread = float(m.group(1))
            margin = (hs - aws) if side == 'home' else (aws - hs)
            adj = margin + spread
            if abs(adj) < 1e-9:
                return 'PUSH'
            return 'WIN' if adj > 0 else 'LOSS'
    if hs == aws:
        return 'PUSH'
    home_won = hs > aws
    won = home_won if side == 'home' else (not home_won)
    return 'WIN' if won else 'LOSS'


def auto_grade() -> Dict[str, Any]:
    index = _score_index()
    graded, still_pending, unmatched = [], [], []
    with _LOCK:
        entries = load_entries()
        for e in entries:
            if e.get('grade', 'PENDING') != 'PENDING':
                continue
            if e.get('action') == 'PASS':
                still_pending.append({'id': e.get('id'), 'matchup': e.get('matchup'), 'reason': 'pass is not graded'})
                continue
            score = _find_score(e, index)
            if not score:
                unmatched.append({'id': e.get('id'), 'matchup': e.get('matchup'), 'reason': 'no settled score found'})
                continue
            g = _grade_pick(str(e.get('intuition_pick') or ''), str(e.get('market') or ''), score)
            if g is None:
                unmatched.append({'id': e.get('id'), 'matchup': e.get('matchup'), 'reason': 'could not read the logged pick against the final score'})
                continue
            mg = _grade_pick(str(e.get('model_pick') or ''), 'total' if str(e.get('market')) == 'total' else str(e.get('market') or ''), score)
            e['grade'] = g
            e['graded_at'] = _now().isoformat()
            e['grade_source'] = score.get('source')
            e['final_score'] = f"{score.get('away')} {score.get('away_score'):g}, {score.get('home')} {score.get('home_score'):g}"
            if mg:
                e['model_grade'] = mg
            graded.append({'id': e.get('id'), 'matchup': e.get('matchup'), 'grade': g, 'model_grade': mg,
                           'final_score': e['final_score'], 'source': score.get('source')})
        snapshot = {
            'ran_at': _now().isoformat(),
            'graded': len(graded),
            'still_unsettled': len(unmatched),
            'sources': list(SCORE_DIRS) if not os.environ.get('QISO_INTUITION_SCORES') else [os.environ.get('QISO_INTUITION_SCORES')],
        }
        if graded:
            _save_entries(entries, meta={'last_auto_grade': snapshot})
        else:
            _save_entries_meta_only(snapshot)
    return {
        'ok': True,
        'graded': graded,
        'graded_count': len(graded),
        'unsettled': unmatched,
        'skipped': still_pending,
        'snapshot': snapshot,
        'head_to_head': head_to_head(),
        'pattern_breakdown': pattern_breakdown(),
    }


def _load_log_doc() -> Dict[str, Any]:
    p = log_path()
    if not p.is_file():
        return {'version': 1, 'entries': []}
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
    except Exception:
        return {'version': 1, 'entries': []}
    if isinstance(data, list):
        return {'version': 1, 'entries': data}
    return data if isinstance(data, dict) else {'version': 1, 'entries': []}


def _save_entries(entries: List[Dict[str, Any]], meta: Optional[Dict[str, Any]] = None) -> None:  # noqa: F811
    p = log_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    doc = _load_log_doc()
    doc['version'] = 1
    doc['entries'] = entries
    if meta:
        doc.update(meta)
    tmp = p.with_suffix(p.suffix + '.tmp')
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding='utf-8')
    os.replace(tmp, p)


def _save_entries_meta_only(snapshot: Dict[str, Any]) -> None:
    with_entries = load_entries()
    _save_entries(with_entries, meta={'last_auto_grade': snapshot})


def export_backup() -> Dict[str, Any]:
    doc = _load_log_doc()
    entries = load_entries()
    return {
        'kind': 'qiso-human-intuition-backup',
        'version': 1,
        'exported_at': _now().isoformat(),
        'entries': entries,
        'last_auto_grade': doc.get('last_auto_grade'),
        'count': len(entries),
    }


def import_backup(payload: Any) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    if not isinstance(payload, dict):
        return None, 'JSON object required'
    incoming = payload.get('entries')
    if not isinstance(incoming, list):
        return None, 'entries list required'
    added, skipped = 0, 0
    with _LOCK:
        entries = load_entries()
        ids = {str(e.get('id')) for e in entries}
        keys = {(str(e.get('event_id') or ''), str(e.get('game_date') or ''), str(e.get('matchup') or ''), str(e.get('intuition_pick') or '')) for e in entries}
        for raw in incoming:
            if not isinstance(raw, dict):
                skipped += 1
                continue
            eid = str(raw.get('id') or '')
            key = (str(raw.get('event_id') or ''), str(raw.get('game_date') or ''), str(raw.get('matchup') or ''), str(raw.get('intuition_pick') or ''))
            if (eid and eid in ids) or (key[2] and key in keys and key[0]):
                skipped += 1
                continue
            entry = dict(raw)
            if not entry.get('id'):
                entry['id'] = uuid.uuid4().hex[:12]
            if entry.get('grade') not in GRADES:
                entry['grade'] = 'PENDING'
            entries.append(entry)
            ids.add(str(entry['id']))
            keys.add(key)
            added += 1
        if added:
            meta = {}
            if isinstance(payload.get('last_auto_grade'), dict):
                meta['last_auto_grade'] = payload['last_auto_grade']
            _save_entries(entries, meta=meta or None)
    return {'ok': True, 'imported': added, 'skipped_duplicates': skipped, 'count': len(load_entries())}, None


def pattern_breakdown() -> Dict[str, Any]:
    entries = load_entries()
    rows = []
    for key, label in PATTERN_ROWS:
        group = [e for e in entries if pattern_key(e) == key]
        graded = [e for e in group if e.get('grade') in ('WIN', 'LOSS', 'PUSH')]
        w = sum(1 for e in graded if e.get('grade') == 'WIN')
        l = sum(1 for e in graded if e.get('grade') == 'LOSS')
        p = sum(1 for e in graded if e.get('grade') == 'PUSH')
        # H2H: disagreements only. Prefer stored model_grade; else override WIN means intuition beat QISO, override LOSS means QISO won.
        hi = qiso = 0
        for e in graded:
            if e.get('action') != 'OVERRIDE':
                continue
            if e.get('model_grade') in ('WIN', 'LOSS'):
                if e.get('grade') == 'WIN' and e.get('model_grade') == 'LOSS':
                    hi += 1
                elif e.get('grade') == 'LOSS' and e.get('model_grade') == 'WIN':
                    qiso += 1
            else:
                if e.get('grade') == 'WIN':
                    hi += 1
                elif e.get('grade') == 'LOSS':
                    qiso += 1
        rows.append({
            'key': key, 'pattern': label, 'logged': len(group),
            'wins': w, 'losses': l, 'pushes': p,
            'record': f'{w}–{l}' + (f'–{p}' if p else ''),
            'h2h_intuition': hi, 'h2h_qiso': qiso,
            'h2h': f'{hi}–{qiso}',
            'pending': sum(1 for e in group if e.get('grade', 'PENDING') == 'PENDING'),
        })
    doc = _load_log_doc()
    return {'rows': rows, 'last_auto_grade': doc.get('last_auto_grade')}


def render_pattern_section() -> str:
    pb = pattern_breakdown()
    rows = ''.join(
        f'<tr><td>{_e(r["pattern"])}</td><td>{r["logged"]}</td><td>{_e(r["record"])}</td><td>{_e(r["h2h"])}</td><td>{r["pending"]}</td></tr>'
        for r in pb['rows'])
    last = pb.get('last_auto_grade') or {}
    last_line = (f'Last auto-grade: {_e(last.get("ran_at"))}, graded {last.get("graded", 0)}.' if last else 'Auto-grade has not been run yet.')
    return f'''
<section class="hi-card" id="hi-patterns">
  <h2>Pattern-Level Performance</h2>
  <p class="hi-muted">Live graded W-L and Intuition-vs-QISO head-to-head by pattern. Starts at 0–0 until games finish and are graded. {_e(last_line)}</p>
  <div class="hi-scroll"><table class="hi-table" id="hi-pattern-table"><thead><tr>
    <th>Pattern</th><th>Logged</th><th>Graded W-L</th><th>Intuition vs QISO</th><th>Pending</th>
  </tr></thead><tbody>{rows}</tbody></table></div>
  <div style="margin-top:10px">
    <button type="button" class="hi-btn" id="hi-auto-grade">Auto-Grade Settled Games</button>
    <a class="hi-btn" id="hi-export" href="/api/intuition/export">Export JSON</a>
    <label class="hi-btn" for="hi-import-file" style="display:inline-block">Import JSON</label>
    <input type="file" id="hi-import-file" accept="application/json,.json" hidden>
    <span id="hi-v2-msg" class="hi-muted"></span>
  </div>
</section>'''


def render_combo_panel() -> str:
    return '''
  <div id="hi-combo" class="hi-combo">
    <h3 class="hi-sub">Check Intuition Combo</h3>
    <p class="hi-muted">Check 2–8 picks above, then run the existing Kalshi expected-loss guardrail. Read-only: it does not change live math.</p>
    <button type="button" class="hi-btn" id="hi-combo-btn">Check Intuition Combo</button>
    <button type="button" class="hi-btn" id="hi-log-top">Log Top Intuition Picks</button>
    <div id="hi-combo-out" class="hi-muted">No combo checked yet.</div>
  </div>'''


# ------------------------------------------------------------------ nav
_NAV_LINKS_RE = re.compile(r'(<div class="nav-links">)(.*?)(</div>)', re.S)
_INJ_LINK_END_RE = re.compile(r'<a class="nav-link inj-tab[^"]*" href="/injuries">.*?</a>', re.S)
_WL_LINK_END_RE = re.compile(r'<a class="nav-link[^"]*" href="/record">.*?</a>', re.S)

INTUITION_NAV_CSS = '''<style id="rcr-nb48-nav-css">
.topbar .nav-link.intuition-tab,.nav-links .nav-link.intuition-tab{border:1px solid rgba(240,184,73,.75) !important;color:#ffd98a !important;
background:linear-gradient(180deg,rgba(240,184,73,.14),rgba(18,12,4,.9)) !important;text-shadow:0 0 6px rgba(240,184,73,.6) !important}
.topbar .nav-link.intuition-tab:hover,.topbar .nav-link.intuition-tab.active{background:linear-gradient(180deg,#ffe2a3,#f0b849 60%,#b8862f) !important;color:#1a1003 !important;text-shadow:none !important}
</style>'''


def apply_intuition_nav(doc: str, active: bool = False) -> str:
    """Add the HUMAN INTUITION tab right after INJURY REPORT in the shared top nav. Idempotent."""
    if '<div class="nav-links">' not in doc:
        return doc

    def fix(m):
        inner = m.group(2)
        if 'href="/intuition"' in inner:
            return m.group(0)
        link = '<a class="nav-link intuition-tab%s" href="/intuition">HUMAN INTUITION</a>' % (' active' if active else '')
        anchor = _INJ_LINK_END_RE.search(inner) or _WL_LINK_END_RE.search(inner)
        pos = anchor.end() if anchor else len(inner.rstrip())
        return m.group(1) + inner[:pos] + link + inner[pos:] + m.group(3)

    doc = _NAV_LINKS_RE.sub(fix, doc, count=1)
    if 'id="rcr-nb48-nav-css"' not in doc and 'href="/intuition"' in doc:
        doc = doc.replace('</head>', INTUITION_NAV_CSS + '</head>', 1) if '</head>' in doc else INTUITION_NAV_CSS + doc
    return doc


# ------------------------------------------------------------------ page
PAGE_CSS = '''<style id="rcr-nb48-intuition-css">
.hi-hero{border:1px solid rgba(240,184,73,.45);border-left:3px solid #f0b849;padding:16px 18px;margin:8px 0 18px;
background:linear-gradient(135deg,rgba(6,10,16,.9),rgba(20,16,8,.75))}
.hi-hero h1{margin:0 0 6px;font-family:'Orbitron',system-ui,sans-serif;letter-spacing:.14em;font-size:1.35rem;color:#ffd98a}
.hi-hero p{margin:6px 0;color:#d6e2ee}
.hi-kicker{font-size:.66rem;letter-spacing:.22em;text-transform:uppercase;color:#9fe9ff}
.hi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:14px}
.hi-card{border:1px solid rgba(0,212,255,.28);background:linear-gradient(135deg,rgba(6,10,16,.85),rgba(12,18,26,.72));padding:14px 16px;margin:0 0 16px}
.hi-card h2{margin:0 0 10px;font-family:'Orbitron',system-ui,sans-serif;font-size:.82rem;letter-spacing:.18em;text-transform:uppercase;color:#9fe9ff}
.hi-stat{display:inline-block;min-width:110px;margin:4px 8px 4px 0;padding:8px 10px;border:1px solid rgba(0,212,255,.25);background:rgba(4,10,20,.6)}
.hi-stat b{display:block;font-size:1.35rem;color:#fff}.hi-stat span{font-size:.7rem;letter-spacing:.12em;text-transform:uppercase;color:#9fb3c8}
.hi-muted{color:#9fb3c8;font-size:.86rem}
.hi-form{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px}
.hi-form label{display:flex;flex-direction:column;gap:4px;font-size:.72rem;letter-spacing:.1em;text-transform:uppercase;color:#9fe9ff}
.hi-form input,.hi-form select,.hi-form textarea{background:#07101c;color:#f8fafc;border:1px solid #263854;border-radius:6px;padding:7px 8px;font:inherit;font-size:.92rem;text-transform:none;letter-spacing:0}
.hi-form .wide{grid-column:1/-1}
.hi-btn{cursor:pointer;border:1px solid #f0b849;background:rgba(240,184,73,.14);color:#ffd98a;padding:7px 12px;border-radius:6px;font-weight:700;letter-spacing:.08em}
.hi-btn.small{padding:3px 7px;font-size:.72rem;margin:1px}
.hi-btn.danger{border-color:#ff3355;color:#ff8a9a;background:rgba(255,51,85,.1)}
.hi-table{width:100%;border-collapse:collapse;font-size:.86rem}
.hi-table th,.hi-table td{border-bottom:1px solid rgba(38,56,84,.8);padding:6px 6px;text-align:left;vertical-align:top}
.hi-table th{font-size:.66rem;letter-spacing:.12em;text-transform:uppercase;color:#9fe9ff}
.hi-pill{display:inline-block;padding:1px 7px;border-radius:10px;font-size:.72rem;font-weight:700;border:1px solid #263854}
.hi-pill.AGREE{border-color:#00d4ff;color:#9fe9ff}.hi-pill.OVERRIDE{border-color:#f0b849;color:#ffd98a}.hi-pill.PASS{color:#9fb3c8}
.hi-pill.WIN{border-color:#00ff88;color:#8bffc6}.hi-pill.LOSS{border-color:#ff3355;color:#ff8a9a}
#hi-msg{margin-top:8px;min-height:1.2em}
.hi-scroll{overflow-x:auto}
.hi-warn{border-left:3px solid #f0b849;padding:6px 10px;background:rgba(240,184,73,.08);color:#ffe2a3}
.hi-sub{font-family:'Orbitron',system-ui,sans-serif;font-size:.72rem;letter-spacing:.16em;text-transform:uppercase;color:#ffd98a;margin:14px 0 6px}
.hi-tend li{margin:4px 0}
.hi-check{display:flex;gap:6px;align-items:center;font-size:.75rem;color:#ffd98a;margin-bottom:6px}
.hi-combo{margin-top:14px;border-top:1px solid rgba(240,184,73,.3);padding-top:10px}
.hi-combo-status{display:inline-block;padding:4px 10px;border-radius:8px;font-weight:700;margin:8px 0}
.hi-combo-status.green{background:rgba(0,255,136,.15);color:#8bffc6;border:1px solid #00ff88}
.hi-combo-status.amber{background:rgba(240,184,73,.15);color:#ffd98a;border:1px solid #f0b849}
.hi-combo-status.red{background:rgba(255,51,85,.15);color:#ff8a9a;border:1px solid #ff3355}

.hi-picks{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px}
.hi-pick{border:1px solid rgba(240,184,73,.35);padding:12px;background:rgba(8,12,18,.7)}
.hi-pick h3{margin:4px 0;color:#fff;font-size:1rem}
.hi-vs{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:8px 0}
.hi-vs span{display:block;font-size:.66rem;letter-spacing:.12em;text-transform:uppercase;color:#9fe9ff}
.hi-vs b{color:#fff}

</style>'''

PAGE_JS = r'''<script id="rcr-nb48-intuition-js">
(function(){
  var BOARD = window.RCR_HI_BOARD || {games: []};
  var $ = function(id){ return document.getElementById(id); };
  function esc(s){ return String(s == null ? '' : s).replace(/[&<>"']/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]; }); }
  function msg(t, bad){ var m = $('hi-msg'); if (m) { m.textContent = t; m.style.color = bad ? '#ff8a9a' : '#8bffc6'; } }
  function api(method, url, body){
    return fetch(url, {method: method, headers: {'Content-Type': 'application/json'}, body: body ? JSON.stringify(body) : undefined})
      .then(function(r){ return r.json().then(function(j){ return {ok: r.ok, status: r.status, body: j}; }); });
  }
  function fillBoard(){
    var sel = $('hi-game'); if (!sel) return;
    (BOARD.games || []).forEach(function(g, i){
      var o = document.createElement('option'); o.value = String(i);
      o.textContent = (g.sport || '') + ' · ' + g.game + (g.start ? ' · ' + g.start : '');
      sel.appendChild(o);
    });
    sel.addEventListener('change', function(){
      var g = BOARD.games[parseInt(sel.value, 10)]; if (!g) return;
      $('hi-matchup').value = g.game || '';
      $('hi-sport').value = g.sport || '';
      $('hi-market').value = 'spread';
      $('hi-model-pick').value = g.qiso_line || g.qiso_pick || '';
      $('hi-model-prob').value = g.qiso_prob == null ? '' : g.qiso_prob;
      $('hi-event-id').value = g.id || '';
      var dl = $('hi-pick-list'); dl.innerHTML = '';
      [g.qiso_line || g.qiso_pick, g.other_line || g.other].forEach(function(v){ if (v) { var o = document.createElement('option'); o.value = v; dl.appendChild(o); } });
      syncAction();
    });
  }
  function syncAction(){
    var a = $('hi-action').value, ip = $('hi-intuition-pick'), dl = $('hi-pick-list');
    if (a === 'AGREE' && dl.options.length) ip.value = dl.options[0].value;
    if (a === 'OVERRIDE' && dl.options.length > 1) ip.value = dl.options[1].value;
  }
  function rec(r){ return (r.win || 0) + '-' + (r.loss || 0) + ((r.push || 0) ? '-' + r.push : ''); }
  function render(d){
    var s = d.summary || {};
    $('hi-score').innerHTML = [
      ['Logged reads', s.logged], ['Agreements', s.agreements], ['Overrides', s.overrides], ['Passes', s.passes],
      ['Graded W-L', rec(s.record || {})], ['Pending', s.pending],
      ['Agree graded W-L', rec(s.agree_record || {})], ['Override graded W-L', rec(s.override_record || {})]
    ].map(function(x){ return '<div class="hi-stat"><b>' + esc(x[1]) + '</b><span>' + esc(x[0]) + '</span></div>'; }).join('');
    var rows = d.entries || [];
    if (!rows.length) { $('hi-log').innerHTML = '<p class="hi-muted">No intuition reads logged yet.</p>'; return; }
    var h = '<table class="hi-table"><thead><tr><th>Logged</th><th>Matchup</th><th>Market</th><th>Model</th><th>Intuition</th><th>Action</th><th>Conv.</th><th>Factor</th><th>Note</th><th>Grade</th><th></th></tr></thead><tbody>';
    rows.forEach(function(e){
      var grades = ['WIN','LOSS','PUSH','PENDING'].map(function(g){ return '<button type="button" class="hi-btn small" data-grade="' + g + '" data-id="' + esc(e.id) + '">' + g + '</button>'; }).join('');
      h += '<tr><td>' + esc(e.logged_pt || e.logged_at) + '</td><td>' + esc(e.matchup) + (e.sport ? '<br><span class="hi-muted">' + esc(e.sport) + '</span>' : '') + '</td>'
        + '<td>' + esc(e.market) + '</td><td>' + esc(e.model_pick) + (e.model_prob != null ? ' <span class="hi-muted">' + esc(e.model_prob) + '%</span>' : '') + '</td>'
        + '<td>' + esc(e.intuition_pick || '—') + '</td><td><span class="hi-pill ' + esc(e.action) + '">' + esc(e.action) + '</span></td>'
        + '<td>' + esc(e.conviction) + '</td><td>' + esc(e.factor) + '</td><td>' + esc(e.note) + '</td>'
        + '<td><span class="hi-pill ' + esc(e.grade) + '">' + esc(e.grade || 'PENDING') + '</span><br>' + grades + '</td>'
        + '<td><button type="button" class="hi-btn small danger" data-del="' + esc(e.id) + '">DELETE</button></td></tr>';
    });
    $('hi-log').innerHTML = h + '</tbody></table>';
  }
  function refresh(){ return api('GET', '/api/intuition').then(function(r){ if (r.ok) render(r.body); }); }
  document.addEventListener('DOMContentLoaded', function(){
    fillBoard();
    $('hi-action').addEventListener('change', syncAction);
    $('hi-form').addEventListener('submit', function(ev){
      ev.preventDefault();
      var ip = $('hi-intuition-pick');
      var body = {
        matchup: $('hi-matchup').value, sport: $('hi-sport').value, market: $('hi-market').value,
        model_pick: $('hi-model-pick').value, model_prob: $('hi-model-prob').value,
        intuition_pick: ip.value, action: $('hi-action').value, conviction: $('hi-conviction').value,
        factor: $('hi-factor').value, note: $('hi-note').value, event_id: $('hi-event-id').value
      };
      api('POST', '/api/intuition', body).then(function(r){
        if (!r.ok) { msg((r.body && r.body.error) || 'Could not save', true); return; }
        msg('Saved intuition read.'); $('hi-note').value = ''; refresh();
      }).catch(function(){ msg('Network error', true); });
    });
    $('hi-log').addEventListener('click', function(ev){
      var t = ev.target; if (!t || !t.getAttribute) return;
      var gid = t.getAttribute('data-id'), did = t.getAttribute('data-del');
      if (gid) api('POST', '/api/intuition/' + gid + '/grade', {grade: t.getAttribute('data-grade')}).then(refresh);
      if (did && confirm('Delete this intuition read?')) api('DELETE', '/api/intuition/' + did).then(refresh);
    });

    function v2msg(t, bad){ var m = $('hi-v2-msg'); if (m) { m.textContent = t; m.style.color = bad ? '#ff8a9a' : '#8bffc6'; } }
    function checkedLegs(){
      return Array.prototype.slice.call(document.querySelectorAll('.hi-combo-leg:checked')).map(function(x){ return x.value; });
    }
    var comboBtn = $('hi-combo-btn');
    if (comboBtn) comboBtn.addEventListener('click', function(){
      var ids = checkedLegs();
      var out = $('hi-combo-out');
      api('POST', '/api/intuition/combo', {event_ids: ids}).then(function(r){
        if (!r.ok) { out.textContent = (r.body && r.body.error) || 'Combo check failed'; return; }
        var b = r.body;
        var pct = b.combined_implied_probability == null ? 'n/a' : (Math.round(b.combined_implied_probability * 1000) / 10) + '%';
        var el = b.expected_losses == null ? 'n/a' : b.expected_losses;
        var skipped = (b.skipped || []).map(function(x){ return esc(x.matchup || x.event_id) + ': ' + esc(x.reason); }).join('<br>');
        out.innerHTML = '<div class="hi-combo-status ' + esc(b.status) + '">' + esc(b.status_label) + '</div>'
          + '<p>Priced legs: ' + esc(b.priced_legs) + '. Combined implied probability: <b>' + esc(pct) + '</b>. Expected losses: <b>' + esc(el) + '</b> (cap ' + esc(b.max_expected_losses) + ').</p>'
          + '<p class="hi-muted">' + esc(b.odds_note) + '</p>'
          + '<p class="hi-muted">' + esc(b.history_note) + '</p>'
          + (skipped ? '<p class="hi-muted">Skipped:<br>' + skipped + '</p>' : '');
      }).catch(function(){ out.textContent = 'Network error'; });
    });
    var logTop = $('hi-log-top');
    if (logTop) logTop.addEventListener('click', function(){
      var ids = checkedLegs();
      api('POST', '/api/intuition/log-picks', {event_ids: ids}).then(function(r){
        if (!r.ok) { v2msg((r.body && r.body.error) || 'Could not log picks', true); return; }
        v2msg('Logged ' + r.body.added + ' pick(s); skipped ' + r.body.skipped + ' duplicate(s).');
        refresh();
        location.reload();
      });
    });
    var ag = $('hi-auto-grade');
    if (ag) ag.addEventListener('click', function(){
      api('POST', '/api/intuition/auto-grade', {}).then(function(r){
        if (!r.ok) { v2msg('Auto-grade failed', true); return; }
        v2msg('Auto-grade checked settled scores: graded ' + r.body.graded_count + ', still unsettled ' + (r.body.unsettled || []).length + '.');
        location.reload();
      });
    });
    var imp = $('hi-import-file');
    if (imp) imp.addEventListener('change', function(){
      var f = imp.files && imp.files[0]; if (!f) return;
      f.text().then(function(t){
        var body; try { body = JSON.parse(t); } catch (e) { v2msg('Import file is not valid JSON', true); return; }
        return api('POST', '/api/intuition/import', body).then(function(r){
          if (!r.ok) { v2msg((r.body && r.body.error) || 'Import failed', true); return; }
          v2msg('Imported ' + r.body.imported + ', skipped ' + r.body.skipped_duplicates + ' duplicate(s).');
          location.reload();
        });
      });
    });
    refresh();
  });
})();
</script>'''


def _e(v: Any) -> str:
    return html.escape(str(v if v is not None else ''))


def render_intuition_page() -> str:
    from qiso import tools_pages as T
    entries = load_entries()
    s = summary(entries)
    ss = screenshot_status()
    board = board_games()
    seed_html = render_seed_section()

    n = ss['screenshot_count']
    seed_n = int((seed_profile() or {}).get('screenshots_ingested') or 0)
    if n:
        shot_line = f'<p><b>{n}</b> screenshot file{"s" if n != 1 else ""} found in <code>{INGEST_DIR_REL}</code>.</p>'
    elif seed_n:
        shot_line = (f'<p><b>{seed_n} screenshots ingested</b> and transcribed into <code>{SEED_REL}</code>. '
                     f'The image files themselves are not in this deployment.</p>')
    else:
        shot_line = (f'<p><b>0 local screenshots ingested yet.</b> Drop past-pick screenshots into '
                     f'<code>{INGEST_DIR_REL}</code> and this card will count them.</p>')
    parsed_line = (f'<p class="hi-muted">Parsed pick files in that folder: {len(ss["parsed_files"])}'
                   + (' (' + ', '.join(_e(x) for x in ss['parsed_files']) + ')' if ss['parsed_files'] else '') + '.</p>')
    notes = ''.join(f'<li>{_e(x)}</li>' for x in ss['discovery_notes'])

    def rec(r):
        return f"{r['win']}-{r['loss']}" + (f"-{r['push']}" if r['push'] else '')

    stats = ''.join(f'<div class="hi-stat"><b>{_e(v)}</b><span>{_e(k)}</span></div>' for k, v in [
        ('Logged reads', s['logged']), ('Agreements', s['agreements']), ('Overrides', s['overrides']),
        ('Passes', s['passes']), ('Graded W-L', rec(s['record'])), ('Pending', s['pending']),
        ('Agree graded W-L', rec(s['agree_record'])), ('Override graded W-L', rec(s['override_record']))])

    opts = lambda vals: ''.join(f'<option value="{_e(v)}">{_e(v)}</option>' for v in vals)
    board_note = (f'{len(board["games"])} lined games on the {board["slate"] or "latest"} board'
                  if board['games'] else 'No live board games available right now; enter the matchup manually.')

    body = f'''
<section class="hi-hero" id="hi-thesis">
  <div class="hi-kicker">Rock City Read · QISO · Research layer</div>
  <h1>HUMAN INTUITION</h1>
  <p>The model sets the baseline. This tab is where human intuition gets logged: the specific unmodeled factors behind a read
  (injury or news context, coaching and scheme, motivation or spot, line and market feel, or pure gut), and whether those
  human overrides beat the signals-only baseline over time.</p>
  <p class="hi-muted">Tracking only. Completely isolated from the live <code>tuning_v2</code> weights: nothing logged here changes a model pick.</p>
</section>

{render_h2h_section()}

{render_picks_section()}

<section class="hi-card" id="hi-archive">
  <h2>Screenshot Archive &amp; Seed Pattern Profile</h2>
  {shot_line}
  {parsed_line}
  <p class="hi-muted">Discovery check (Dec 26, 2026):</p>
  <ul class="hi-muted">{notes}</ul>
  {seed_html}
  {render_kalshi_video_section()}
</section>

<section class="hi-card" id="hi-log-form">
  <h2>Live Intuition Log &amp; Override</h2>
  <p class="hi-muted">{_e(board_note)}. Pick a game to prefill the model side, or type a matchup manually.</p>
  <form id="hi-form" class="hi-form" autocomplete="off">
    <label class="wide">Board game<select id="hi-game"><option value="">Manual entry</option></select></label>
    <label>Matchup<input id="hi-matchup" name="matchup" required placeholder="Away @ Home"></label>
    <label>Sport<input id="hi-sport" name="sport" placeholder="NFL"></label>
    <label>Market<select id="hi-market" name="market">{opts(MARKETS)}</select></label>
    <label>Model pick<input id="hi-model-pick" name="model_pick"></label>
    <label>Model prob %<input id="hi-model-prob" name="model_prob" inputmode="decimal"></label>
    <label>Action<select id="hi-action" name="action">{opts(ACTIONS)}</select></label>
    <label>Intuition pick<input id="hi-intuition-pick" name="intuition_pick" list="hi-pick-list"><datalist id="hi-pick-list"></datalist></label>
    <label>Conviction<select id="hi-conviction" name="conviction">{opts((1, 2, 3, 4, 5))}</select></label>
    <label>Factor<select id="hi-factor" name="factor">{opts(FACTORS)}</select></label>
    <label class="wide">Note (optional)<textarea id="hi-note" name="note" rows="2" maxlength="500"></textarea></label>
    <input type="hidden" id="hi-event-id">
    <div class="wide"><button class="hi-btn" type="submit">LOG INTUITION READ</button><div id="hi-msg"></div></div>
  </form>
</section>

{render_pattern_section()}

<section class="hi-card" id="hi-scorecard">
  <h2>Model vs. Intuition Scorecard</h2>
  <div id="hi-score">{stats}</div>
  <p class="hi-muted">Graded W-L counts only entries graded WIN, LOSS, or PUSH. Override graded W-L is the record of Peter's override picks.</p>
</section>

<section class="hi-card" id="hi-log-card">
  <h2>Intuition Log</h2>
  <div id="hi-log" class="hi-scroll"><p class="hi-muted">{'No intuition reads logged yet.' if not entries else str(len(entries)) + ' logged reads.'}</p></div>
</section>
'''
    board_json = json.dumps(board).replace('</', '<' + chr(92) + '/')
    js = '<script>window.RCR_HI_BOARD = ' + board_json + ';</script>' + PAGE_JS
    doc = T._shell('Human Intuition', '/intuition', body, extra_css=PAGE_CSS, extra_js=js)
    return apply_intuition_nav(doc, active=True)

"""Talking bet log for QISO: fact-only, non-judgmental rule feedback after settled bets.

After every settled bet/game, evaluate the bet against QISO's system rules and produce ONE
short, plain-English sentence that ends with "rule followed." or "rule broken.". No judgment,
no lecturing, just the fact.

Rule dimensions supported (only checked when the bet record actually carries the data):
  1. early_lock    - locked before the line moved vs. chased a late move
  2. late_addition - added a leg inside the cutoff window (default 60 minutes before start)
  3. league_gate   - quarantined league (soccer, paper-only) or below the league speak-up threshold
  4. stake_cap     - within the 5% max cap (1.5% on heavy favorites at -400 or shorter) vs. over it
  5. edge_floor    - cleared the +2% edge floor, or took / skipped a sub-floor coin-flip edge

Storage: logs/bet_log_feedback.jsonl (one JSON object per line), idempotent by entry_id.

Public API:
  evaluate_settled_bet(bet_record)            -> entry dict with the plain-English sentence
  record_settled_bet(bet_record, log_path)    -> evaluate + append (idempotent by entry_id)
  backfill_from_ledger(db_path, limit, ...)   -> fact-only entries from settled ledger forecasts
  read_bet_log(limit, date, rule_status, ...) -> entries + spoken_summary for voice playback
  bet_log_voice_response(command, ...)        -> {'intent','spoken_text','data'} for voice routers
  number_to_words / spoken_spread / spoken_minutes / spoken_percent -> voice-friendly numbers
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LOG_PATH = ROOT / 'logs/bet_log_feedback.jsonl'
DEFAULT_LEDGER_PATH = ROOT / 'data/ledger/prospective.db'
PT = ZoneInfo('America/Los_Angeles')

MAX_STAKE_PCT = 0.05             # 5% max stake per game
HEAVY_FAV_MAX_STAKE_PCT = 0.015  # 1.5% max on heavy favorites (-400 or shorter)
HEAVY_FAV_ODDS = -400.0
MIN_EDGE = 0.02                  # +2% minimum edge over market no-vig
LATE_CUTOFF_MINUTES = 60.0       # adding a leg inside 60 minutes of start breaks the rule
QUARANTINED_SPORTS = {'soccer', 'epl', 'mls', 'premier league'}

SPORT_LABELS = {
    'nfl': 'NFL', 'nba': 'NBA', 'nhl': 'NHL', 'cfb': 'college football', 'ncaaf': 'college football',
    'cbb': 'college basketball', 'ncaab': 'college basketball', 'soccer': 'soccer', 'epl': 'soccer',
}
KICKOFF_SPORTS = {'nfl', 'cfb', 'ncaaf', 'soccer', 'epl'}
TIPOFF_SPORTS = {'nba', 'cbb', 'ncaab', 'wnba'}


# --------------------------------------------------------------------------------------
# Spoken-number helpers
# --------------------------------------------------------------------------------------
_ONES = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten',
         'eleven', 'twelve', 'thirteen', 'fourteen', 'fifteen', 'sixteen', 'seventeen', 'eighteen', 'nineteen']
_TENS = ['', '', 'twenty', 'thirty', 'forty', 'fifty', 'sixty', 'seventy', 'eighty', 'ninety']


def number_to_words(n: int) -> str:
    """0..9999 -> English words ('thirty', 'one hundred five')."""
    n = int(n)
    if n < 0:
        return 'minus ' + number_to_words(-n)
    if n < 20:
        return _ONES[n]
    if n < 100:
        t, o = divmod(n, 10)
        return _TENS[t] + (f'-{_ONES[o]}' if o else '')
    if n < 1000:
        h, r = divmod(n, 100)
        return f'{_ONES[h]} hundred' + (f' {number_to_words(r)}' if r else '')
    if n < 10000:
        th, r = divmod(n, 1000)
        return f'{number_to_words(th)} thousand' + (f' {number_to_words(r)}' if r else '')
    return str(n)


def _spoken_magnitude(x: float) -> str:
    """Absolute value with halves spoken naturally: 5.5 -> 'five and a half', 0.5 -> 'a half'."""
    x = abs(float(x))
    whole = int(math.floor(x + 1e-9))
    frac = x - whole
    if abs(frac - 0.5) < 1e-6:
        return 'a half' if whole == 0 else f'{number_to_words(whole)} and a half'
    if frac < 1e-6:
        return number_to_words(whole)
    txt = f'{x:g}'
    ip, _, dp = txt.partition('.')
    return f"{number_to_words(int(ip))} point {' '.join(number_to_words(int(d)) for d in dp)}"


def spoken_number(x: float, signed: bool = False) -> str:
    x = float(x)
    mag = _spoken_magnitude(x)
    if x < 0:
        return f'minus {mag}'
    if signed and x > 0:
        return f'plus {mag}'
    return mag


def spoken_spread(x: float) -> str:
    """-5.5 -> 'minus five and a half'; 3 -> 'plus three'; 0 -> 'pick em'."""
    x = float(x)
    if abs(x) < 1e-9:
        return 'pick em'
    return spoken_number(x, signed=True)


def spoken_minutes(m: float) -> str:
    m = float(m)
    if abs(m - round(m)) < 1e-6:
        n = int(round(m))
        return f"{number_to_words(n)} minute{'s' if n != 1 else ''}"
    return f'{_spoken_magnitude(m)} minutes'


def spoken_percent(p: float, already_percent: bool = False) -> str:
    """0.02 -> 'two percent'; 0.015 -> 'one and a half percent'."""
    v = float(p) if already_percent else float(p) * 100.0
    return f'{_spoken_magnitude(round(v, 2))} percent'


def _start_word(sport: str) -> str:
    s = (sport or '').strip().lower()
    if s in TIPOFF_SPORTS:
        return 'tipoff'
    if s in KICKOFF_SPORTS:
        return 'kickoff'
    return 'the start'


def _sport_label(sport: str) -> str:
    s = (sport or '').strip().lower()
    return SPORT_LABELS.get(s, s or 'this')


# --------------------------------------------------------------------------------------
# Record helpers
# --------------------------------------------------------------------------------------
def _get(rec: Dict[str, Any], *keys: str) -> Any:
    for k in keys:
        if k in rec and rec[k] is not None and rec[k] != '':
            return rec[k]
    return None


def _float(v: Any) -> Optional[float]:
    if v is None or v == '':
        return None
    try:
        f = float(str(v).replace('+', '')) if isinstance(v, str) else float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _bool(v: Any) -> Optional[bool]:
    if v is None or v == '':
        return None
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ('1', 'true', 'yes', 'y', 't'):
        return True
    if s in ('0', 'false', 'no', 'n', 'f'):
        return False
    return None


def _parse_ts(v: Any) -> Optional[datetime]:
    if not v:
        return None
    try:
        dt = datetime.fromisoformat(str(v).replace('Z', '+00:00'))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _the(name: str) -> str:
    name = str(name or '').strip()
    if not name:
        return 'this pick'
    return name if name.lower().startswith('the ') else f'the {name}'


def _game_label(rec: Dict[str, Any]) -> str:
    g = _get(rec, 'game', 'matchup', 'event_name')
    if g:
        return str(g)
    away, home = _get(rec, 'away', 'away_name'), _get(rec, 'home', 'home_name')
    if away and home:
        return f'{away} at {home}'
    return str(_get(rec, 'event_id', 'event') or 'unknown game')


def _pick_label(rec: Dict[str, Any]) -> str:
    return str(_get(rec, 'pick', 'selection', 'call') or '')


def _pick_type(rec: Dict[str, Any]) -> str:
    t = str(_get(rec, 'pick_type', 'market_type', 'market', 'bet_type') or '').strip().lower()
    if t in ('ml', 'moneyline', 'winner', 'h2h'):
        return 'moneyline'
    if t in ('spread', 'ats', 'handicap'):
        return 'spread'
    if t in ('total', 'totals', 'ou', 'over_under', 'over/under'):
        return 'total'
    return t


def _pick_phrase(rec: Dict[str, Any]) -> str:
    """'the Chiefs moneyline', 'the Bulls total', 'the Packers'."""
    pick = _pick_label(rec)
    ptype = _pick_type(rec)
    base = _the(pick) if pick else _the(_game_label(rec))
    if ptype in ('moneyline', 'total') and ptype not in pick.lower():
        return f'{base} {ptype}'
    return base


def _norm_result(v: Any) -> str:
    s = str(v or '').strip().lower()
    if s in ('win', 'won', 'w', 'hit'):
        return 'win'
    if s in ('loss', 'lost', 'lose', 'l', 'miss'):
        return 'loss'
    if s in ('push', 'tie', 'p'):
        return 'push'
    return s or 'unknown'


def _entry_id(rec: Dict[str, Any]) -> str:
    given = _get(rec, 'entry_id', 'bet_id', 'id')
    if given:
        return str(given)
    key = '|'.join(str(x) for x in (
        _get(rec, 'date', 'game_date') or '', _game_label(rec), _pick_label(rec),
        _get(rec, 'sport', 'league') or '', _get(rec, 'leg_index') or '',
    ))
    return 'bl_' + hashlib.sha1(key.encode('utf-8')).hexdigest()[:12]


def _date_of(rec: Dict[str, Any]) -> str:
    d = _get(rec, 'date', 'game_date')
    if d:
        return str(d)[:10]
    for k in ('start_utc', 'start', 'settled_at', 'settled', 'locked_at'):
        dt = _parse_ts(rec.get(k))
        if dt:
            return dt.astimezone(PT).strftime('%Y-%m-%d')
    return datetime.now(PT).strftime('%Y-%m-%d')


def _is_skip(rec: Dict[str, Any]) -> bool:
    return str(_get(rec, 'action', 'decision') or 'bet').strip().lower() in ('skip', 'skipped', 'pass', 'paper', 'paper_only')


# --------------------------------------------------------------------------------------
# Rule checks: each returns (category, status, sentence) or None when not applicable
# --------------------------------------------------------------------------------------
Check = Tuple[str, str, str]


def _check_late_addition(rec: Dict[str, Any]) -> Optional[Check]:
    if not _bool(_get(rec, 'added_leg', 'is_added_leg', 'late_addition')):
        return None
    mins = _float(_get(rec, 'minutes_before_start', 'added_minutes_before_start', 'minutes_before_kickoff'))
    if mins is None:
        added_at = _parse_ts(_get(rec, 'added_at', 'locked_at', 'placed_at'))
        start = _parse_ts(_get(rec, 'start_utc', 'start', 'kickoff_utc'))
        if added_at and start:
            mins = (start - added_at).total_seconds() / 60.0
    if mins is None:
        return None
    cutoff = _float(_get(rec, 'late_cutoff_minutes')) or LATE_CUTOFF_MINUTES
    when = _start_word(str(_get(rec, 'sport', 'league') or ''))
    if mins < 0:
        return ('late_addition', 'broken', f'You added a leg after {when}, rule broken.')
    if mins < cutoff:
        return ('late_addition', 'broken', f'You added a leg {spoken_minutes(mins)} before {when}, rule broken.')
    return ('late_addition', 'followed',
            f'You added a leg {spoken_minutes(mins)} before {when}, outside the late-addition window, rule followed.')


def _check_early_lock(rec: Dict[str, Any]) -> Optional[Check]:
    pick = _pick_label(rec)
    lock_line = _float(_get(rec, 'locked_line', 'line_at_lock', 'pick_line'))
    close_line = _float(_get(rec, 'closing_line', 'line_after', 'close_line'))
    chased = _bool(_get(rec, 'chased_line', 'chased'))
    locked_at = _parse_ts(_get(rec, 'locked_at', 'placed_at'))
    moved_at = _parse_ts(_get(rec, 'line_moved_at', 'moved_at'))
    start = _parse_ts(_get(rec, 'start_utc', 'start', 'kickoff_utc'))
    ptype = _pick_type(rec)

    if chased:
        if lock_line is not None and ptype == 'spread':
            return ('early_lock', 'broken',
                    f'You locked {_the(pick)} at {spoken_spread(lock_line)} after the line had already moved, rule broken.')
        return ('early_lock', 'broken', f'You locked {_the(pick)} after the line had already moved, rule broken.')

    if (lock_line is not None and close_line is not None and abs(lock_line - close_line) > 1e-9
            and ptype in ('spread', 'total', '')):
        before_move = True if not (locked_at and moved_at) else locked_at <= moved_at
        if ptype == 'total':
            low = pick.lower()
            side = 'over' if 'over' in low else ('under' if 'under' in low else '')
            game = _game_label(rec)
            lock_txt, close_txt = spoken_number(lock_line), spoken_number(close_line)
            label = f'{side} {lock_txt}'.strip()
            if before_move:
                return ('early_lock', 'followed',
                        f'You locked the {label} in {game} before the total moved to {close_txt}, rule followed.')
            return ('early_lock', 'broken',
                    f'You locked the {label} in {game} after the total moved from {close_txt}, rule broken.')
        if before_move:
            return ('early_lock', 'followed',
                    f'You locked {_the(pick)} at {spoken_spread(lock_line)} before the line moved to {spoken_spread(close_line)}, rule followed.')
        return ('early_lock', 'broken',
                f'You locked {_the(pick)} at {spoken_spread(lock_line)} after the line moved from {spoken_spread(close_line)}, rule broken.')

    lock_p = _float(_get(rec, 'locked_no_vig_prob', 'pick_no_vig_prob'))
    close_p = _float(_get(rec, 'closing_no_vig_prob', 'close_no_vig_prob'))
    if lock_p is not None and close_p is not None and abs(close_p - lock_p) >= 0.005:
        direction = 'toward it' if close_p > lock_p else 'away from it'
        return ('early_lock', 'followed', f'You locked {_pick_phrase(rec)} before the market moved {direction}, rule followed.')

    if locked_at and start and locked_at > start:
        when = _start_word(str(_get(rec, 'sport', 'league') or ''))
        return ('early_lock', 'broken', f'You locked {_pick_phrase(rec)} after {when}, rule broken.')
    return None


def _check_league_gate(rec: Dict[str, Any]) -> Optional[Check]:
    sport = str(_get(rec, 'sport', 'league') or '').strip().lower()
    skipped = _is_skip(rec)
    quarantined = _bool(_get(rec, 'quarantined', 'paper_only_league'))
    if quarantined is None:
        status = str(_get(rec, 'sport_status', 'league_status') or '').lower()
        quarantined = ('quarantin' in status or 'paper' in status) or sport in QUARANTINED_SPORTS
    label = _sport_label(sport)
    if quarantined:
        if skipped:
            return ('league_gate', 'followed',
                    f'You kept the {label} match on {_game_label(rec)} paper-only, rule followed.')
        return ('league_gate', 'broken', f'You played a quarantined {label} match against the paper-only rule, rule broken.')

    conf = _float(_get(rec, 'confidence_prob', 'model_prob', 'pick_prob'))
    threshold = _float(_get(rec, 'league_threshold', 'speak_up_threshold', 'confidence_threshold'))
    below = _bool(_get(rec, 'below_league_threshold'))
    if below is None and conf is not None and threshold is not None:
        c = conf / 100.0 if conf > 1.0 else conf
        t = threshold / 100.0 if threshold > 1.0 else threshold
        below = c < t
    if below is not None:
        if below and not skipped:
            return ('league_gate', 'broken', f'You played {_pick_label(rec) or _game_label(rec)} below the {label} speak-up threshold, rule broken.')
        if below and skipped:
            return ('league_gate', 'followed', f'You skipped {_pick_phrase(rec)} below the {label} speak-up threshold, rule followed.')
        if not skipped:
            return ('league_gate', 'followed', f'You stayed above the {label} speak-up threshold on {_pick_phrase(rec)}, rule followed.')
    if sport and not skipped and _bool(_get(rec, 'approved_league')):
        return ('league_gate', 'followed', f'You stayed inside an approved league with {_pick_phrase(rec)}, rule followed.')
    return None


def _stake_pct(rec: Dict[str, Any]) -> Optional[float]:
    pct = _float(_get(rec, 'stake_pct', 'pct_of_bankroll', 'stake_fraction'))
    if pct is not None:
        return pct / 100.0 if pct > 1.0 else pct
    stake = _float(_get(rec, 'stake', 'stake_dollars'))
    bank = _float(_get(rec, 'bankroll', 'bankroll_before'))
    if stake is not None and bank:
        return stake / bank
    return None


def _check_stake_cap(rec: Dict[str, Any]) -> Optional[Check]:
    pct = _stake_pct(rec)
    if pct is None:
        return None
    odds = _float(_get(rec, 'odds', 'american_odds', 'price'))
    heavy = odds is not None and odds <= HEAVY_FAV_ODDS
    cap = _float(_get(rec, 'stake_cap_pct'))
    if cap is not None and cap > 1.0:
        cap = cap / 100.0
    if cap is None:
        cap = HEAVY_FAV_MAX_STAKE_PCT if heavy else MAX_STAKE_PCT
    phrase = _pick_phrase(rec)
    cap_txt = 'heavy-favorite cap' if heavy and cap <= HEAVY_FAV_MAX_STAKE_PCT + 1e-9 else 'bankroll cap'
    if pct > cap + 1e-9:
        return ('stake_cap', 'broken',
                f'You staked {spoken_percent(pct)} of your bankroll on {phrase}, over the {spoken_percent(cap)} {cap_txt}, rule broken.')
    return ('stake_cap', 'followed', f'You kept your stake inside the {cap_txt} on {phrase}, rule followed.')


def _check_edge_floor(rec: Dict[str, Any]) -> Optional[Check]:
    edge = _float(_get(rec, 'edge', 'model_edge', 'edge_after_vig'))
    if edge is None:
        mp = _float(_get(rec, 'model_prob', 'pick_prob'))
        kp = _float(_get(rec, 'market_prob', 'market_no_vig_prob', 'market_novig_pick'))
        if mp is not None and kp is not None:
            edge = (mp / 100.0 if mp > 1 else mp) - (kp / 100.0 if kp > 1 else kp)
    if edge is None:
        return None
    if abs(edge) > 1.0:
        edge = edge / 100.0
    floor = _float(_get(rec, 'min_edge'))
    floor = MIN_EDGE if floor is None else (floor / 100.0 if floor > 1.0 else floor)
    skipped = _is_skip(rec)
    phrase = _pick_phrase(rec)
    if edge < floor:
        if skipped:
            return ('edge_floor', 'followed', f'You skipped the coin-flip edge under {spoken_percent(floor)} on {phrase}, rule followed.')
        return ('edge_floor', 'broken', f'You took a coin-flip edge under {spoken_percent(floor)} on {phrase}, rule broken.')
    if skipped:
        return None
    pick = _pick_label(rec)
    return ('edge_floor', 'followed',
            f'You took {_the(pick) if pick else phrase} with an edge of {spoken_percent(edge)}, above the {spoken_percent(floor)} floor, rule followed.')


def _check_pregame(rec: Dict[str, Any]) -> Optional[Check]:
    personal = _get(rec, 'locked_at', 'placed_at')
    made = _parse_ts(personal or _get(rec, 'generated', 'generated_at'))
    start = _parse_ts(_get(rec, 'start_utc', 'start', 'kickoff_utc'))
    if not made or not start:
        return None
    when = _start_word(str(_get(rec, 'sport', 'league') or ''))
    subject, verb = ('You', 'locked') if personal else ('The system', 'recorded')
    if made < start:
        return ('pregame_timing', 'followed', f'{subject} {verb} {_pick_phrase(rec)} before {when}, rule followed.')
    return ('pregame_timing', 'broken', f'{subject} {verb} {_pick_phrase(rec)} after {when}, rule broken.')


_CHECKS = (_check_late_addition, _check_early_lock, _check_league_gate, _check_stake_cap, _check_edge_floor)


def evaluate_settled_bet(bet_record: Dict[str, Any]) -> Dict[str, Any]:
    """Evaluate one settled bet and return a log entry with one fact-only sentence.

    When several rules apply, a broken rule is reported first (order: late addition, early lock,
    league gate, stake cap, edge floor); otherwise the first applicable followed rule is used.
    With no rule data, falls back to pregame timing, then to a plain sentence that makes no
    rule claim (rule_status 'not_checked').
    """
    rec = dict(bet_record or {})
    results = [c for c in (fn(rec) for fn in _CHECKS) if c is not None]
    broken = [c for c in results if c[1] == 'broken']
    chosen: Optional[Check] = broken[0] if broken else (results[0] if results else None)
    if chosen is None:
        chosen = _check_pregame(rec)
    if chosen is None:
        chosen = ('none', 'not_checked', f'You settled {_pick_phrase(rec)} with no rule data recorded.')
    category, status, sentence = chosen
    return {
        'entry_id': _entry_id(rec),
        'date': _date_of(rec),
        'game': _game_label(rec),
        'sport': str(_get(rec, 'sport', 'league') or '').upper(),
        'pick': _pick_label(rec),
        'result': _norm_result(_get(rec, 'result')),
        'rule_status': status,
        'rule_category': category,
        'sentence': re.sub(r'\s+', ' ', sentence).strip(),
        'created_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'rules_checked': [{'rule_category': c[0], 'rule_status': c[1]} for c in results],
    }


# --------------------------------------------------------------------------------------
# Storage
# --------------------------------------------------------------------------------------
def _read_all(log_path: Path) -> List[Dict[str, Any]]:
    p = Path(log_path)
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def append_entry(entry: Dict[str, Any], log_path: Optional[Path] = None) -> Tuple[Dict[str, Any], bool]:
    log_path = Path(log_path) if log_path else DEFAULT_LOG_PATH
    """Append an entry unless its entry_id already exists. Returns (stored_entry, appended?)."""
    p = Path(log_path)
    for e in _read_all(p):
        if e.get('entry_id') == entry.get('entry_id'):
            return e, False
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open('a', encoding='utf-8') as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + '\n')
    return entry, True


def record_settled_bet(bet_record: Dict[str, Any], log_path: Optional[Path] = None) -> Dict[str, Any]:
    log_path = Path(log_path) if log_path else DEFAULT_LOG_PATH
    """Evaluate a settled bet and append it to the log (idempotent by entry_id)."""
    stored, appended = append_entry(evaluate_settled_bet(bet_record), log_path)
    out = dict(stored)
    out['appended'] = appended
    return out


def _count_word(n: int) -> str:
    return number_to_words(n) if n < 100 else str(n)


def read_bet_log(
    limit: int = 10,
    date: Optional[str] = None,
    rule_status: Optional[str] = None,
    log_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Return recent bet-log entries (chronological, newest last) plus a spoken_summary ready for voice."""
    log_path = Path(log_path) if log_path else DEFAULT_LOG_PATH
    entries = _read_all(log_path)
    if date:
        entries = [e for e in entries if str(e.get('date', ''))[:10] == str(date)[:10]]
    status = (rule_status or '').strip().lower() or None
    if status not in ('followed', 'broken'):
        status = None
    if status:
        entries = [e for e in entries if e.get('rule_status') == status]
    total_followed = sum(1 for e in entries if e.get('rule_status') == 'followed')
    total_broken = sum(1 for e in entries if e.get('rule_status') == 'broken')
    try:
        limit = max(0, int(limit))
    except (TypeError, ValueError):
        limit = 10
    # Most recent `limit` entries, kept in chronological order (newest last).
    shown = entries[-limit:] if limit else entries

    on_date = f' on {date}' if date else ''
    if not shown:
        if status == 'broken':
            spoken = f'Your bet log shows no broken rules{on_date}.'
        elif status == 'followed':
            spoken = f'Your bet log shows no followed rules{on_date} yet.'
        else:
            spoken = f'Your bet log is empty{on_date or " so far"}.'
    else:
        n = len(shown)
        noun = 'entry' if n == 1 else 'entries'
        verb = 'is' if n == 1 else 'are'
        if status:
            head = f'Here {verb} {_count_word(n)} {status}-rule {noun}{on_date}.'
        else:
            head = (f'Here {verb} your last {_count_word(n)} bet log {noun}{on_date}: '
                    f'{_count_word(total_followed)} followed and {_count_word(total_broken)} broken.')
        spoken = head + ' ' + ' '.join(str(e.get('sentence', '')) for e in reversed(shown))
    return {
        'count': len(shown),
        'total_matching': len(entries),
        'followed': total_followed,
        'broken': total_broken,
        'filter': {'limit': limit, 'date': date, 'rule_status': status},
        'entries': shown,
        'spoken_summary': re.sub(r'\s+', ' ', spoken).strip(),
    }


# --------------------------------------------------------------------------------------
# Voice
# --------------------------------------------------------------------------------------
_BET_LOG_RE = re.compile(
    r'\b(bet log|betting log|rule check|rule log|rules? broken|broken rules?|rules? followed|followed rules?)\b'
    r'|\bdid i (follow|break) (the |any )?rules?\b|\bfollow(ed)? the rules?\b',
    re.I,
)


def is_bet_log_command(command: str) -> bool:
    return bool(_BET_LOG_RE.search(command or ''))


def bet_log_voice_response(command: str = '', limit: int = 5, log_path: Optional[Path] = None) -> Dict[str, Any]:
    """Voice-router style response ({'intent','spoken_text','data'}) for bet-log playback."""
    log_path = Path(log_path) if log_path else DEFAULT_LOG_PATH
    low = (command or '').lower()
    status = None
    if re.search(r'\b(rules? broken|broken rules?|break (the |any )?rules?|broke)\b', low):
        status = 'broken'
    elif re.search(r'\b(rules? followed|followed rules?)\b', low):
        status = 'followed'
    m = re.search(r'\b(20\d{2}-\d{2}-\d{2})\b', low)
    data = read_bet_log(limit=limit, date=m.group(1) if m else None, rule_status=status, log_path=log_path)
    return {'intent': 'bet_log', 'spoken_text': data['spoken_summary'], 'data': data}


def bet_log_record_summary(limit: int = 3, log_path: Optional[Path] = None) -> str:
    log_path = Path(log_path) if log_path else DEFAULT_LOG_PATH
    """Short bet-log sentence block to append under the 'my record' voice command."""
    data = read_bet_log(limit=limit, log_path=log_path)
    if not data['entries']:
        return ''
    n = len(data['entries'])
    head = f"Your last {_count_word(n)} bet log {'entry' if n == 1 else 'entries'}:"
    return head + ' ' + ' '.join(str(e.get('sentence', '')) for e in reversed(data['entries']))


# --------------------------------------------------------------------------------------
# Ledger backfill
# --------------------------------------------------------------------------------------
def _team_names_index() -> Dict[str, Tuple[str, str]]:
    """event_id -> (home_name, away_name) from committed daily report / snapshot JSON."""
    idx: Dict[str, Tuple[str, str]] = {}
    files = sorted((ROOT / 'reports/daily').glob('*.json')) + sorted((ROOT / 'data/ledger/snapshots').glob('*.json'))
    for f in files:
        try:
            d = json.loads(f.read_text(encoding='utf-8'))
        except Exception:
            continue
        for x in (d.get('forecasts') or []) if isinstance(d, dict) else []:
            eid = x.get('event_id')
            if eid and x.get('home_name') and x.get('away_name'):
                idx[str(eid)] = (str(x['home_name']), str(x['away_name']))
    return idx


def backfill_from_ledger(
    db_path: Path = DEFAULT_LEDGER_PATH,
    limit: Optional[int] = None,
    log_path: Optional[Path] = None,
    write: bool = True,
) -> Dict[str, Any]:
    log_path = Path(log_path) if log_path else DEFAULT_LOG_PATH
    """Generate fact-only entries from settled forecasts in the prospective ledger.

    The ledger stores model forecasts (sport, event, generated, start, model probabilities,
    market baseline) and settlements (outcome 0=home, 1=draw, 2=away), not personal bets,
    stakes, or lock times. Backfilled sentences therefore describe what the SYSTEM recorded
    and only use rules the ledger supports: pregame timing (generated vs start) and the soccer
    paper-only quarantine. Stake, late-leg, and personal lock rules are never inferred.
    """
    db_path = Path(db_path)
    if not db_path.exists():
        return {'available': False, 'generated': 0, 'appended': 0, 'entries': []}
    con = sqlite3.connect(f'file:{db_path.resolve()}?mode=ro', uri=True)
    try:
        rows = con.execute(
            'SELECT f.sport, f.event, f.generated, f.start, f.p, s.outcome '
            'FROM forecasts f JOIN settlements s ON f.sport = s.sport AND f.event = s.event '
            'ORDER BY f.start ASC, f.event ASC'
        ).fetchall()
    finally:
        con.close()
    if limit:
        rows = rows[-int(limit):]
    names = _team_names_index()
    entries: List[Dict[str, Any]] = []
    appended = 0
    for sport, event, generated, start, p_raw, outcome in rows:
        try:
            p = json.loads(p_raw)
        except Exception:
            continue
        if not isinstance(p, list) or len(p) < 3:
            continue
        home, away = names.get(str(event), (None, None))
        game = f'{away} at {home}' if home and away else f'event {event}'
        idx = max(range(3), key=lambda i: float(p[i] or 0.0))
        pick = (home or 'home') if idx == 0 else ((away or 'away') if idx == 2 else 'draw')
        sport_l = str(sport).lower()
        when = _start_word(sport_l)
        g_dt, s_dt = _parse_ts(generated), _parse_ts(start)
        date = s_dt.astimezone(PT).strftime('%Y-%m-%d') if s_dt else str(start)[:10]
        label = _sport_label(sport_l)
        if sport_l in QUARANTINED_SPORTS:
            category, status = 'league_gate', 'followed'
            sentence = f'The system recorded the {label} forecast for {_the(pick) if pick != 'draw' else 'a draw'} on {game} as paper-only under the quarantine, rule followed.'
        elif g_dt and s_dt and g_dt < s_dt:
            category, status = 'pregame_timing', 'followed'
            sentence = f'The system recorded the {label} forecast for {_the(pick) if pick != 'draw' else 'a draw'} on {game} before {when}, rule followed.'
        elif g_dt and s_dt:
            category, status = 'pregame_timing', 'broken'
            sentence = f'The system recorded the {label} forecast for {_the(pick) if pick != 'draw' else 'a draw'} on {game} after {when}, rule broken.'
        else:
            continue
        entry = {
            'entry_id': f'ledger:{sport}:{event}',
            'date': date,
            'game': game,
            'sport': str(sport).upper(),
            'pick': pick,
            'result': 'win' if int(outcome) == idx else 'loss',
            'rule_status': status,
            'rule_category': category,
            'sentence': sentence,
            'created_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'source': 'prospective_ledger',
        }
        if write:
            stored, did = append_entry(entry, log_path)
            appended += int(did)
            entries.append(stored)
        else:
            entries.append(entry)
    return {'available': True, 'generated': len(entries), 'appended': appended, 'entries': entries}


if __name__ == '__main__':  # pragma: no cover
    import argparse
    ap = argparse.ArgumentParser(description='QISO talking bet log')
    ap.add_argument('--backfill', action='store_true')
    ap.add_argument('--limit', type=int, default=10)
    ap.add_argument('--status', default=None)
    a = ap.parse_args()
    if a.backfill:
        r = backfill_from_ledger()
        print(json.dumps({k: v for k, v in r.items() if k != 'entries'}))
    print(read_bet_log(limit=a.limit, rule_status=a.status)['spoken_summary'])

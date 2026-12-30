"""Closing Line Value (CLV) badges for the QISO dashboard.

Resolves, for any pick, whether it beat the closing line and returns a structured
badge state:

  positive  clv > 0   green pill    "Beat close +2.4 pts" / "Beat close +3.1%"
  negative  clv < 0   red pill      "Missed close −1.8 pts" / "Missed close −2.1%"
  neutral   clv == 0  slate pill    "Matched close (0.0)"
  pending   no close  muted pill    "CLV: pending close"
  unavailable         muted pill    "CLV: no closing line" (game is over but no
                                    verified closing line was matched)

Sources, in priority order:
  1. data/ledger/clv.sqlite (qiso.clv_tracker) when both the pick-time line and
     the closing line are recorded.
  2. logs/locked_picks.json (voice "lock it") when a locked pick also carries a
     recorded closing line.
  3. data/clv_summary.json: compact, privacy-clean verified historical CLV from
     public DraftKings (ESPN) and Kalshi closing lines, Nov 28 - Dec 18, 2026.

A closing number is never invented: a pick with no recorded close is pending
(not started) or unavailable (already started/finished).

For tracking and entertainment only; not betting advice.
"""
from __future__ import annotations

import html as _html
import json
import re
import sqlite3
from datetime import datetime, timezone
from functools import lru_cache
from html import escape
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CLV_DB = ROOT / 'data/ledger/clv.sqlite'
DEFAULT_LOCKED_PATH = ROOT / 'logs/locked_picks.json'
DEFAULT_SUMMARY_PATH = ROOT / 'data/clv_summary.json'
DEFAULT_HISTORY_PATH = ROOT / 'logs/clv_historical_estimate.json'
PICKS_DIR = ROOT / 'reports/daily/picks'

CSS_CLASS = {
    'positive': 'clv-pos',
    'negative': 'clv-neg',
    'neutral': 'clv-even',
    'pending': 'clv-pending',
    'unavailable': 'clv-pending',
}

CLV_CSS = """
.clv-badge{display:inline-block;padding:3px 10px;border-radius:999px;font-size:.8rem;font-weight:700;line-height:1.4;white-space:nowrap;margin:2px 4px 2px 0;border:1px solid transparent;vertical-align:middle}
.clv-pos{background:#065f46;color:#d1fae5;border-color:#10b981}
.clv-neg{background:#7f1d1d;color:#fee2e2;border-color:#ef4444}
.clv-even{background:#334155;color:#f1f5f9;border-color:#94a3b8}
.clv-pending{background:#0f1a2c;color:#94a3b8;border-color:#334155;font-weight:600}
.clv-ou{font-weight:600;opacity:.9;margin-right:3px}
.clv-tracker{background:var(--panel,#111c30);border:1px solid var(--border,#263854);border-radius:16px;padding:20px 22px;margin:24px 0}
.clv-tracker h2{margin:0 0 8px 0;color:var(--gold,#e2c37e)}
.clv-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:12px 0}
.clv-stat{background:#0c1626;border:1px solid var(--border,#263854);border-radius:12px;padding:12px 14px}
.clv-stat .n{font-size:1.35rem;font-weight:800}
.clv-stat .l{color:var(--muted,#cbd5e1);font-size:.86rem}
.clv-list{list-style:none;padding:0;margin:10px 0 0 0;display:grid;gap:8px}
.clv-list li{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;background:#0c1626;border:1px solid #1e293b;border-radius:10px;padding:8px 12px}
.clv-list .clv-meta{color:var(--muted,#cbd5e1);font-size:.85rem}
"""


# --------------------------------------------------------------------------- helpers
def _norm(s: Any) -> str:
    s = _html.unescape(str(s or '')).lower()
    s = s.replace('&', ' and ')
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9 ]+', ' ', s)).strip()


def _sport(s: Any) -> str:
    s = str(s or '').strip().upper()
    return 'SOCCER' if s in ('EPL', 'SOCCER') else s


def _split_game(game: Any):
    g = _html.unescape(str(game or ''))
    g = re.sub(r'\(neutral site\)', '', g, flags=re.I).strip()
    parts = re.split(r'\s+(?:@|vs\.?)\s+', g, maxsplit=1)
    if len(parts) == 2:
        return _norm(parts[0]), _norm(parts[1])
    return '', _norm(g)


def _team_match(a: str, b: str) -> bool:
    """Loose team-name match: full name, or short nickname ("Warriors" vs "Golden State Warriors")."""
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return False
    if a == b:
        return True
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    if len(short) < 3:
        return False
    return long_.endswith(' ' + short) or long_.startswith(short + ' ')


def _num(v: Any) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f:  # NaN
        return None
    return f


def _fmt_value(v: float, unit: str) -> str:
    sign = '+' if v > 0 else ('\u2212' if v < 0 else '')
    return f"{sign}{abs(v):.1f}{'%' if unit == 'prob_pts' else ' pts'}"


def badge_from_clv(clv: Optional[float], unit: str = 'pts', **extra: Any) -> Dict[str, Any]:
    """Build the badge state for a computed CLV value (None -> pending)."""
    if clv is None:
        status, label = 'pending', 'CLV: pending close'
    else:
        # Neutral only when the badge would display 0.0 (one decimal), so the colour always matches the label.
        clv = round(float(clv), 1) + 0.0
        if clv > 0:
            status, label = 'positive', f'Beat close {_fmt_value(clv, unit)}'
        elif clv < 0:
            status, label = 'negative', f'Missed close {_fmt_value(clv, unit)}'
        else:
            status, label = 'neutral', 'Matched close (0.0)'
    out = {'status': status, 'css_class': CSS_CLASS[status], 'label': label,
           'clv': clv if clv is None else round(float(clv), 2), 'unit': unit}
    out.update(extra)
    return out


def _state_badge(status: str, label: str, **extra: Any) -> Dict[str, Any]:
    out = {'status': status, 'css_class': CSS_CLASS[status], 'label': label, 'clv': None, 'unit': None}
    out.update(extra)
    return out


def render_clv_badge(badge: Dict[str, Any], prefix: str = '') -> str:
    cls = badge.get('css_class') or CSS_CLASS.get(badge.get('status', 'pending'), 'clv-pending')
    title = badge.get('title') or ''
    pre = f'<span class="clv-ou">{escape(prefix)}</span>' if prefix else ''
    t = f' title="{escape(title)}"' if title else ''
    return (f'<span class="clv-badge {escape(cls)}" data-clv-status="{escape(str(badge.get("status", "")))}"{t}>'
            f'{pre}{escape(str(badge.get("label", "")))}</span>')


# --------------------------------------------------------------------------- data loading
def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return -1.0


@lru_cache(maxsize=4)
def _load_summary_cached(path: str, mtime: float) -> List[Dict[str, Any]]:
    p = Path(path)
    if mtime < 0:
        return []
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
    except Exception:
        return []
    if isinstance(data, dict) and 'records' in data:
        return [r for r in data['records'] if isinstance(r, dict)]
    return _distil_history(data) if isinstance(data, dict) else []


def _distil_history(d: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Fallback: distil logs/clv_historical_estimate.json on the fly (same fields as data/clv_summary.json)."""
    out: List[Dict[str, Any]] = []
    picks = d.get('picks') or {}
    for p in picks.get('ledger', []) or []:
        if p.get('status') == 'matched' and p.get('clv_prob_points') is not None:
            out.append({'src': 'ledger', 'id': str(p.get('espn_event_id')), 'sport': p.get('sport'),
                        'date': p.get('game_date'), 'game': p.get('game'), 'type': 'winner', 'pick': p.get('pick'),
                        'result': p.get('result'), 'market': 'moneyline', 'unit': 'prob_pts',
                        'clv': p['clv_prob_points'], 'pick_line': p.get('pick_fair_prob'),
                        'close_line': p.get('close_fair_prob'), 'close_src': 'Kalshi'})
    for p in picks.get('daily_and_notion', []) or []:
        if p.get('status') != 'matched':
            continue
        srcname = 'daily' if p.get('source') == 'daily_picks_csv' else 'notion'
        base = {'src': srcname, 'id': str(p.get('espn_event_id')), 'sport': p.get('sport'), 'date': p.get('game_date'),
                'game': p.get('game'), 'pick': p.get('pick'), 'result': p.get('result'), 'close_src': 'DraftKings'}
        if p.get('pick_type') == 'total':
            if p.get('clv_points') is not None:
                out.append({**base, 'type': 'total', 'market': 'total', 'unit': 'pts', 'clv': p['clv_points'],
                            'pick_line': p.get('pick_total'), 'close_line': p.get('close_total')})
            continue
        if p.get('clv_spread_points') is not None:
            out.append({**base, 'type': 'winner', 'market': 'spread', 'unit': 'pts', 'clv': p['clv_spread_points'],
                        'pick_line': p.get('pick_spread_picked_team'), 'close_line': p.get('close_spread_picked_team')})
        if p.get('clv_prob_points') is not None:
            out.append({**base, 'type': 'winner', 'market': 'moneyline', 'unit': 'prob_pts', 'clv': p['clv_prob_points'],
                        'pick_line': p.get('pick_fair_prob'), 'close_line': p.get('close_fair_prob')})
    return out


def load_history(summary_path: Path = DEFAULT_SUMMARY_PATH, history_path: Path = DEFAULT_HISTORY_PATH) -> List[Dict[str, Any]]:
    summary_path, history_path = Path(summary_path), Path(history_path)
    recs = _load_summary_cached(str(summary_path), _mtime(summary_path))
    if not recs:
        recs = _load_summary_cached(str(history_path), _mtime(history_path))
    return recs


def _read_sqlite_records(db_path: Path = DEFAULT_CLV_DB) -> List[Dict[str, Any]]:
    db_path = Path(db_path)
    if not db_path.is_file():
        return []
    try:
        con = sqlite3.connect(db_path.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)
        con.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in con.execute('SELECT * FROM clv_records').fetchall()]
        finally:
            con.close()
    except sqlite3.Error:
        return []


def _read_locked(path: Path = DEFAULT_LOCKED_PATH) -> List[Dict[str, Any]]:
    p = Path(path)
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
    except Exception:
        return []
    if isinstance(data, dict):
        data = data.get('locked') or data.get('picks') or []
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


def _sqlite_clv(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Live CLV from a clv_records row, only when both pick-time and closing lines exist."""
    if not row.get('close_time_utc'):
        return None
    mt = str(row.get('market_type') or '').lower()
    if mt == 'spread' and row.get('clv_spread_pts') is not None:
        return {'clv': float(row['clv_spread_pts']), 'unit': 'pts', 'market': 'spread'}
    if mt == 'total' and row.get('clv_total_pts') is not None:
        return {'clv': float(row['clv_total_pts']), 'unit': 'pts', 'market': 'total'}
    if row.get('clv_prob_pts') is not None:
        return {'clv': float(row['clv_prob_pts']), 'unit': 'prob_pts', 'market': mt or 'moneyline'}
    return None


def _locked_clv(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Live CLV from a locked pick, only when it carries both the locked line and a closing line."""
    for k in ('clv', 'clv_pts', 'clv_prob_pts'):
        v = _num(row.get(k))
        if v is not None and (row.get('closing_line') is not None or row.get('close_line') is not None
                              or row.get('close_no_vig_prob') is not None or k != 'clv' or True):
            unit = 'prob_pts' if k == 'clv_prob_pts' or str(row.get('clv_unit', '')).startswith('prob') else 'pts'
            return {'clv': v, 'unit': unit, 'market': str(row.get('market') or '')}
    market = str(row.get('market') or 'moneyline').lower()
    locked = _num(row.get('original_line', row.get('locked_line')))
    close = _num(row.get('closing_line', row.get('close_line')))
    if market in ('spread', 'total') and locked is not None and close is not None:
        if market == 'spread':
            return {'clv': round(locked - close, 3), 'unit': 'pts', 'market': 'spread'}
        side = str(row.get('pick') or '').lower()
        if 'over' in side:
            return {'clv': round(close - locked, 3), 'unit': 'pts', 'market': 'total'}
        if 'under' in side:
            return {'clv': round(locked - close, 3), 'unit': 'pts', 'market': 'total'}
    lp, cp = _num(row.get('pick_no_vig_prob')), _num(row.get('close_no_vig_prob'))
    if lp is not None and cp is not None:
        return {'clv': round((cp - lp) * 100.0, 3), 'unit': 'prob_pts', 'market': market}
    return None


# --------------------------------------------------------------------------- event-id index
@lru_cache(maxsize=2)
def _event_index_cached(picks_dir: str, sig: str) -> Dict[str, List[Dict[str, str]]]:
    import csv
    idx: Dict[str, List[Dict[str, str]]] = {}
    for f in sorted(Path(picks_dir).glob('picks-2026-*.csv')):
        try:
            with f.open(newline='', encoding='utf-8') as fh:
                for r in csv.DictReader(fh):
                    eid = str(r.get('event_id') or '').strip()
                    if not eid:
                        continue
                    key = f"{_sport(r.get('sport'))}|{_norm(r.get('away'))}|{_norm(r.get('home'))}"
                    idx.setdefault(key, []).append({'id': eid, 'date': str(r.get('as_of') or ''),
                                                   'state': str(r.get('game_state') or 'pre').lower()})
        except Exception:
            continue
    return idx


def _event_index(picks_dir: Path = PICKS_DIR) -> Dict[str, List[Dict[str, str]]]:
    picks_dir = Path(picks_dir)
    try:
        sig = f"{len(list(picks_dir.glob('picks-2026-*.csv')))}:{max((_mtime(p) for p in picks_dir.glob('picks-2026-*.csv')), default=0)}"
    except OSError:
        sig = '0'
    return _event_index_cached(str(picks_dir), sig)


def lookup_event(sport: Any, game: Any, date: Optional[str] = None) -> Optional[Dict[str, str]]:
    away, home = _split_game(game)
    hits = _event_index().get(f"{_sport(sport)}|{away}|{home}") or []
    if date:
        for h in hits:
            if h['date'] == str(date)[:10]:
                return h
        return None
    return hits[-1] if hits else None


# --------------------------------------------------------------------------- lookup
def _history_candidates(sport: Any, game: Any, date: Optional[str], event_id: Optional[str],
                        history: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    sp = _sport(sport)
    if event_id:
        hits = [r for r in history if r.get('id') == str(event_id) and (not sp or _sport(r.get('sport')) == sp)]
        if hits:
            return hits
    away, home = _split_game(game)
    out = []
    for r in history:
        if sp and _sport(r.get('sport')) != sp:
            continue
        if date and str(r.get('date')) != str(date)[:10]:
            continue
        ra, rh = _split_game(r.get('game'))
        if _team_match(away, ra) and _team_match(home, rh):
            out.append(r)
    if not date and not event_id:
        ids = {r.get('id') for r in out}
        if len(ids) > 1:  # same matchup on several dates: ambiguous, do not guess
            return []
    return out


def _pick_side(pick: Any, pick_type: str, game: Any) -> Optional[str]:
    p = _norm(re.sub(r'\bwin\b', '', str(pick or ''), flags=re.I))
    if pick_type == 'total':
        if p.startswith('over'):
            return 'over'
        if p.startswith('under'):
            return 'under'
        return None
    away, home = _split_game(game)
    if p in ('draw', 'tie'):
        return 'draw'
    if _team_match(p, home):
        return 'home'
    if _team_match(p, away):
        return 'away'
    return None


def _record_side(rec: Dict[str, Any]) -> Optional[str]:
    return _pick_side(rec.get('pick'), rec.get('type', 'winner'), rec.get('game'))


def _started(start: Optional[str], state: Optional[str], now: Optional[datetime] = None) -> bool:
    if state and str(state).lower() in ('post', 'final', 'in', 'live'):
        return True
    if not start:
        return False
    try:
        s = str(start).replace(' PST', '-08:00').replace(' PDT', '-07:00').replace('Z', '+00:00')
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt <= (now or datetime.now(timezone.utc))
    except Exception:
        return False


def get_pick_clv_badge(
    game: Any,
    sport: Any,
    pick_type: str = 'winner',
    pick: Any = None,
    date: Optional[str] = None,
    event_id: Optional[str] = None,
    market: Optional[str] = None,
    started: Optional[bool] = None,
    *,
    db_path: Path = DEFAULT_CLV_DB,
    locked_path: Path = DEFAULT_LOCKED_PATH,
    history: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Return the CLV badge state for one pick.

    pick_type: 'winner' (moneyline/spread side) or 'total' (over/under).
    market: optional preference 'spread' | 'moneyline' | 'total' for historical records.
    started: True when the game has started/finished (no close -> 'unavailable' instead of 'pending').
    """
    pick_type = 'total' if str(pick_type or '').lower() in ('total', 'totals', 'over_under', 'ou') else 'winner'
    if not event_id:
        ev = lookup_event(sport, game, date)
        if ev:
            event_id = ev['id']
            if started is None:
                started = _started(None, ev.get('state'))
    base = {'game': _html.unescape(str(game or '')), 'sport': _sport(sport), 'pick_type': pick_type,
            'pick': _html.unescape(str(pick or '')), 'date': date, 'event_id': event_id}

    # 1) live tracker DB
    want_markets = ('total',) if pick_type == 'total' else ('moneyline', 'spread')
    for row in _read_sqlite_records(db_path):
        if str(row.get('market_type', '')).lower() not in want_markets:
            continue
        if event_id and str(row.get('event_id')) != str(event_id):
            continue
        if not event_id:
            continue
        if pick and pick_type == 'total':
            side = _pick_side(pick, 'total', game)
            if side and _norm(row.get('selection')) != side:
                continue
        live = _sqlite_clv(row)
        if live:
            return badge_from_clv(live['clv'], live['unit'], source='clv_tracker', market=live['market'],
                                  title='Recorded by the QISO CLV tracker (pick-time vs closing line)', **base)

    # 2) locked picks log
    for row in _read_locked(locked_path):
        if str(row.get('status', 'locked')).lower() == 'skipped':
            continue
        same = (event_id and str(row.get('event_id') or '') == str(event_id)) or (
            _norm(row.get('game')) and _norm(row.get('game')) == _norm(game))
        if not same:
            continue
        rm = str(row.get('market') or 'moneyline').lower()
        if (pick_type == 'total') != (rm == 'total'):
            continue
        if pick and row.get('pick') and pick_type == 'winner':
            if not _team_match(re.sub(r'\bwin\b', '', str(row.get('pick'))), re.sub(r'\bwin\b', '', str(pick))):
                continue
        live = _locked_clv(row)
        if live:
            return badge_from_clv(live['clv'], live['unit'], source='locked_picks', market=live['market'],
                                  title='Locked pick: locked line vs recorded closing line', **base)

    # 3) verified historical CLV
    hist = load_history() if history is None else history
    cands = _history_candidates(sport, game, date, event_id, hist)
    cands = [r for r in cands if r.get('type') == pick_type]
    if market:
        pref = [r for r in cands if r.get('market') == market]
        cands = pref or cands
    if cands:
        order = {'spread': 0, 'total': 0, 'moneyline': 1}
        if market == 'moneyline':
            order = {'moneyline': 0, 'spread': 1, 'total': 1}
        cands = sorted(cands, key=lambda r: (0 if r.get('src') == 'daily' else 1, order.get(r.get('market'), 2)))
        rec = cands[0]
        clv = float(rec['clv'])
        flipped = False
        if pick:
            want = _pick_side(pick, pick_type, game or rec.get('game'))
            have = _record_side(rec)
            if want and have and want != have:
                if 'draw' in (want, have):
                    cands = []
                else:
                    clv, flipped = -clv, True
        if cands:
            unit = rec.get('unit', 'pts')
            src = {'Kalshi': 'Kalshi', 'DraftKings': 'DraftKings'}.get(rec.get('close_src'), rec.get('close_src'))
            title = f"Verified public closing line ({src}); recorded pick: {rec.get('pick')}"
            if flipped:
                title += ' (CLV flipped to the opposite side)'
            return badge_from_clv(clv, unit, source=f"historical_{rec.get('src')}", market=rec.get('market'),
                                  recorded_pick=rec.get('pick'), result=rec.get('result'), flipped=flipped,
                                  close_source=src, title=title, **base)

    if started:
        return _state_badge('unavailable', 'CLV: no closing line', source=None,
                            title='No verified closing line matched for this pick', **base)
    return _state_badge('pending', 'CLV: pending close', source=None,
                        title='Closing line not recorded yet', **base)


# --------------------------------------------------------------------------- summary
def _agg(vals: List[float]) -> Dict[str, Any]:
    n = len(vals)
    shown = [round(v, 1) + 0.0 for v in vals]
    beat = sum(1 for v in shown if v > 0)
    lost = sum(1 for v in shown if v < 0)
    push = n - beat - lost
    return {
        'n': n, 'beat': beat, 'matched_close': push, 'missed': lost,
        'beat_rate_pct': round(100.0 * beat / n, 1) if n else None,
        'beat_rate_excl_matched_pct': round(100.0 * beat / (beat + lost), 1) if (beat + lost) else None,
        'avg_clv': round(sum(vals) / n, 3) if n else None,
    }


def _history_badge(rec: Dict[str, Any]) -> Dict[str, Any]:
    b = badge_from_clv(float(rec['clv']), rec.get('unit', 'pts'))
    b.update({'game': rec.get('game'), 'sport': rec.get('sport'), 'date': rec.get('date'), 'pick': rec.get('pick'),
              'pick_type': rec.get('type'), 'market': rec.get('market'), 'source': f"historical_{rec.get('src')}",
              'close_source': rec.get('close_src'), 'result': rec.get('result'), 'event_id': rec.get('id')})
    return b


def get_dashboard_clv_summary(
    recent_limit: int = 20,
    *,
    db_path: Path = DEFAULT_CLV_DB,
    locked_path: Path = DEFAULT_LOCKED_PATH,
) -> Dict[str, Any]:
    hist = load_history()
    groups: Dict[str, List[float]] = {}
    for r in hist:
        key = {'ledger': 'ledger_winner_moneyline', 'daily': 'daily_', 'notion': 'notion_'}.get(r.get('src'), 'other_')
        if r.get('src') != 'ledger':
            key += f"{r.get('type')}_{r.get('market')}"
        groups.setdefault(key, []).append(float(r['clv']))

    live_rows = []
    for row in _read_sqlite_records(db_path):
        live = _sqlite_clv(row)
        if live:
            b = badge_from_clv(live['clv'], live['unit'])
            b.update({'event_id': row.get('event_id'), 'sport': row.get('sport'), 'pick': row.get('selection'),
                      'market': row.get('market_type'), 'source': 'clv_tracker'})
            live_rows.append(b)
    locked = _read_locked(locked_path)
    locked_rows = []
    for row in locked:
        if str(row.get('status', 'locked')).lower() == 'skipped':
            continue
        live = _locked_clv(row)
        if live:
            b = badge_from_clv(live['clv'], live['unit'])
        else:
            b = get_pick_clv_badge(row.get('game'), row.get('league'), 'total' if str(row.get('market')) == 'total' else 'winner',
                                   row.get('pick'), event_id=row.get('event_id') or None,
                                   db_path=db_path, locked_path=Path('/nonexistent'), history=hist)
        b.update({'game': row.get('game'), 'sport': row.get('league'), 'pick': row.get('pick'), 'source_locked': True})
        locked_rows.append(b)

    hist_badges = [_history_badge(r) for r in hist]
    all_badges = live_rows + locked_rows + hist_badges
    overall = _agg([float(b['clv']) for b in all_badges if b.get('clv') is not None])
    recent = sorted(hist_badges, key=lambda b: str(b.get('date') or ''), reverse=True)
    # Prefer the daily picks (spread/total) and keep one row per pick.
    recent = [b for b in recent if not (b.get('source') == 'historical_daily' and b.get('market') == 'moneyline')][:recent_limit]

    return {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'overall': overall,
        'by_group': {k: {**_agg(v), 'unit': 'prob_pts' if 'moneyline' in k else 'pts'} for k, v in sorted(groups.items())},
        'live_tracker': {'closed': len(live_rows), 'recorded': len(_read_sqlite_records(db_path))},
        'locked_picks': locked_rows,
        'locked_count': len(locked_rows),
        'recent': recent,
        'picks': all_badges,
        'note': 'Positive CLV = the line moved toward the pick before close. Historical CLV uses verified public '
                'DraftKings (via ESPN) and Kalshi closing lines. For tracking and entertainment only; not betting advice.',
    }


# --------------------------------------------------------------------------- HTML rendering
def _clv_bar_html(o: Dict[str, Any]) -> str:
    """Segmented neon bar: beat close (green) vs matched (cyan) vs missed close (red)."""
    try:
        beat, match, miss = int(o.get('beat', 0) or 0), int(o.get('matched_close', 0) or 0), int(o.get('missed', 0) or 0)
    except (TypeError, ValueError):
        return ''
    tot = beat + match + miss
    if tot <= 0:
        return ''
    pb, pm, px = (100.0 * v / tot for v in (beat, match, miss))
    return (
        '<div class="clv-bar-wrap" aria-label="Beat, matched and missed close breakdown">'
        '<div class="clv-bar" role="img" '
        f'aria-label="Beat close {pb:.1f}%, matched {pm:.1f}%, missed close {px:.1f}%">'
        f'<span class="seg-beat" style="width:{pb:.2f}%"></span>'
        f'<span class="seg-match" style="width:{pm:.2f}%"></span>'
        f'<span class="seg-miss" style="width:{px:.2f}%"></span>'
        '</div>'
        '<div class="clv-bar-legend">'
        f'<span class="lg-beat"><i></i>Beat close {beat:,} ({pb:.1f}%)</span>'
        f'<span class="lg-match"><i></i>Matched {match:,} ({pm:.1f}%)</span>'
        f'<span class="lg-miss"><i></i>Missed close {miss:,} ({px:.1f}%)</span>'
        '</div></div>'
    )


def render_clv_section(summary: Optional[Dict[str, Any]] = None, recent_limit: int = 12) -> str:
    try:
        s = summary or get_dashboard_clv_summary(recent_limit=recent_limit)
    except Exception:
        return ''
    o = s.get('overall', {})
    rate = o.get('beat_rate_pct')
    stats = [
        (f"{rate:.1f}%" if rate is not None else '—', 'Beat the close (share of settled picks)'),
        (f"{o.get('beat', 0)}", 'Beat close'),
        (f"{o.get('matched_close', 0)}", 'Matched close'),
        (f"{o.get('missed', 0)}", 'Missed close'),
        (f"{o.get('n', 0):,}", 'Settled picks with a verified close'),
    ]
    kinds = ['rate', 'beat', 'match', 'miss', 'total']
    stat_html = ''.join(f'<div class="clv-stat {k}"><div class="n">{escape(v)}</div><div class="l">{escape(l)}</div></div>'
                        for k, (v, l) in zip(kinds, stats))
    bar_html = _clv_bar_html(o)
    grp_labels = {
        'ledger_winner_moneyline': 'Ledger winner picks (Kalshi, prob pts)',
        'daily_winner_spread': 'Daily winner picks — spread (DraftKings, pts)',
        'daily_winner_moneyline': 'Daily winner picks — moneyline (DraftKings, prob pts)',
        'daily_total_total': 'Daily totals (DraftKings, pts)',
        'notion_total_total': 'Notion totals (DraftKings, pts)',
        'notion_winner_moneyline': 'Notion winner picks (prob pts)',
    }
    def _signed(v: Optional[float]) -> str:
        if v is None:
            return '—'
        return ('+' if v > 0 else ('\u2212' if v < 0 else '')) + f'{abs(v):.2f}'

    grp_rows = ''.join(
        f"<tr><td>{escape(grp_labels.get(k, k))}</td><td>{g['n']}</td><td>{_signed(g['avg_clv'])}</td>"
        f"<td>{'—' if g['beat_rate_pct'] is None else str(g['beat_rate_pct']) + '%'}</td></tr>"
        for k, g in s.get('by_group', {}).items()
    )

    def _li(b: Dict[str, Any]) -> str:
        meta = ' · '.join(escape(str(x)) for x in (b.get('date'), b.get('sport'), b.get('game')) if x)
        res = f" · result: {escape(str(b['result']))}" if b.get('result') else ''
        return (f'<li><span><strong>{escape(str(b.get("pick") or ""))}</strong> '
                f'<span class="clv-meta">{meta}{res}</span></span>{render_clv_badge(b)}</li>')

    locked_html = ''
    if s.get('locked_picks'):
        locked_html = '<h3>Locked picks</h3><ul class="clv-list">' + ''.join(_li(b) for b in s['locked_picks']) + '</ul>'
    recent_html = ''.join(_li(b) for b in s.get('recent', [])[:recent_limit]) or '<li class="clv-meta">No settled picks with CLV yet.</li>'
    return (
        '<section class="clv-tracker" id="clv-tracker" aria-label="CLV Tracker">'
        '<h2>CLV Tracker — Closing Line Value</h2>'
        '<p class="clv-meta" style="color:var(--muted,#cbd5e1)">Green = beat the closing line, red = missed it, slate = matched it. '
        'Picks whose game has not closed yet show “CLV: pending close”.</p>'
        f'<div class="clv-stats">{stat_html}</div>'
        f'{bar_html}'
        f'{locked_html}'
        '<h3>Recent settled picks</h3>'
        f'<ul class="clv-list">{recent_html}</ul>'
        '<details><summary>CLV by pick group</summary><table style="width:100%;border-collapse:collapse;margin-top:8px">'
        '<thead><tr><th style="text-align:left">Group</th><th style="text-align:left">Picks</th><th style="text-align:left">Avg CLV</th><th style="text-align:left">Beat rate</th></tr></thead>'
        f'<tbody>{grp_rows}</tbody></table></details>'
        f'<p class="clv-meta" style="color:var(--muted,#cbd5e1);margin-top:10px">{escape(s.get("note", ""))} <a href="/api/clv" style="color:var(--gold,#e2c37e)">JSON: /api/clv</a></p>'
        '</section>'
    )


def _ensure_css(doc: str) -> str:
    # A prior page/theme may contain the base badge rule but omit one or more states.
    # Check the full state set so partially styled pages are repaired instead of skipped.
    required = ('.clv-badge{', '.clv-pos{', '.clv-neg{', '.clv-even{', '.clv-pending{')
    if all(rule in doc for rule in required):
        return doc
    css = CLV_CSS
    if '.clv-badge{' in doc:
        css = '\\n'.join(line for line in CLV_CSS.splitlines() if not any(k in line for k in required if k != '.clv-badge{'))
    if '</style>' in doc:
        return doc.replace('</style>', CLV_CSS + '</style>', 1)
    return doc.replace('</head>', f'<style>{CLV_CSS}</style></head>', 1)


_ROW_RE = re.compile(
    r'(<tr data-league="(?P<lg>[^"]+)"[^>]*>\s*<td><strong>[^<]*</strong></td>\s*<td>(?P<game>.*?)</td>\s*'
    r'<td><strong>(?P<pick>.*?)</strong>)(?P<after></td>\s*<td>.*?</td>\s*<td>(?P<ou>.*?)</td>)',
    re.S,
)
_CARD_RE = re.compile(
    r'(<div class="top-card"><div class="row-between"><strong>(?P<lg>[^<]*)</strong>.*?'
    r'<div class="matchup">(?P<game>.*?)</div>\s*<div class="pick-call">Pick: <strong>(?P<pick>.*?)</strong>.*?</div>)',
    re.S,
)
_SLATE_RE = re.compile(r'Slate date:\s*(\d{4}-\d{2}-\d{2})')


def _ou_side(cell: str) -> Optional[str]:
    t = _html.unescape(re.sub(r'<[^>]+>', '', cell or '')).strip().lower()
    if t.startswith('over'):
        return 'Over'
    if t.startswith('under'):
        return 'Under'
    return None


def inject_daily_clv(doc: str, slate_date: Optional[str] = None) -> str:
    """Add a CLV badge to every pick on the /daily live board, plus the CLV Tracker section."""
    if 'data-clv-status' in doc:
        return doc
    m = _SLATE_RE.search(doc)
    date = slate_date or (m.group(1) if m else None)
    hist = load_history()

    def badge_for(lg: str, game: str, pick: str, pick_type: str = 'winner') -> Dict[str, Any]:
        g = _html.unescape(game)
        ev = lookup_event(lg, g, date)
        started = True if ev and _started(None, ev.get('state')) else None
        if started is None and date:
            # Slate finished on an earlier day -> the game is over even if the CSV was never refreshed.
            try:
                started = str(date)[:10] < datetime.now().strftime('%Y-%m-%d')
            except Exception:
                started = None
        return get_pick_clv_badge(g, lg, pick_type, _html.unescape(pick), date=date,
                                  event_id=ev['id'] if ev else None, started=started, history=hist)

    def row_sub(mm: re.Match) -> str:
        b = badge_for(mm.group('lg'), mm.group('game'), mm.group('pick'))
        pick_badge = ' ' + render_clv_badge(b)
        ou = mm.group('ou')
        side = _ou_side(ou)
        ou_badge = ''
        if side:
            ob = badge_for(mm.group('lg'), mm.group('game'), side, 'total')
            ou_badge = ' ' + render_clv_badge(ob, prefix='O/U')
        after = mm.group('after')
        if ou_badge:
            # append inside the Total Call cell (5th td)
            idx = after.rfind('</td>')
            after = after[:idx] + ou_badge + after[idx:]
        return mm.group(1) + pick_badge + after

    def card_sub(mm: re.Match) -> str:
        b = badge_for(mm.group('lg'), mm.group('game'), mm.group('pick'))
        return mm.group(1) + f'<div class="clv-card-badge">{render_clv_badge(b)}</div>'

    doc = _ROW_RE.sub(row_sub, doc)
    doc = _CARD_RE.sub(card_sub, doc)
    doc = _ensure_css(doc)
    section = render_clv_section()
    if section and 'id="clv-tracker"' not in doc:
        if '</main>' in doc:
            doc = doc.replace('</main>', section + '\n</main>', 1)
        else:
            doc = doc.replace('</body>', section + '</body>', 1)
    return doc


def inject_home_clv(doc: str) -> str:
    """Add the CLV Tracker section below the strict 4-line first screen on /."""
    if 'id="clv-tracker"' in doc:
        return doc
    doc = _ensure_css(doc)
    section = render_clv_section()
    if not section:
        return doc
    anchor = '<div id="full-dashboard"'
    if anchor in doc:
        return doc.replace(anchor, section + '\n\n' + anchor, 1)
    if '</main>' in doc:
        return doc.replace('</main>', section + '\n</main>', 1)
    return doc.replace('</body>', section + '</body>', 1)


def inject_report_clv(doc: str) -> str:
    """Append the CLV Tracker section to the full model report (/daily/report)."""
    if 'id="clv-tracker"' in doc:
        return doc
    doc = _ensure_css(doc)
    section = render_clv_section()
    if section and '</main>' in doc:
        return doc.replace('</main>', section + '\n</main>', 1)
    return doc

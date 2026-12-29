"""Phase 1 QISO upgrades:
1. Proven-only totals (>=52.4% backtest hit rate; otherwise "no play (tier unproven: X%)").
3. Headline v2 (market-blended) pick with raw QISO side note on /daily and /.
5. Strict +3% no-vig edge filter (edge >= +3 pts AND not market-disagree AND not benched).
6. Pick-time + closing-line CLV snapshot tracking and /record CLV summary.
7. Display-only benching of losing league+market segments (>=30 graded picks below 52.4%).
9. Single clear "Official QISO Record" headline with clearly labeled secondary logs on / and /record.
"""
from __future__ import annotations

import csv
import html
import json
import math
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
PICKS_DIR = ROOT / 'reports' / 'daily' / 'picks'
CLV_LOG_PATH = ROOT / 'data' / 'clv_line_log.json'

PROVEN_TOTAL_MIN_HIT = 52.4
MIN_EDGE_PTS = 3.0
BENCH_MIN_PICKS = 30
BENCH_MIN_PCT = 52.4


def _f(v: Any) -> Optional[float]:
    try:
        if v is None or isinstance(v, bool):
            return None
        s = str(v).strip()
        if not s:
            return None
        x = float(s)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _s(v: Any) -> str:
    if v is None:
        return ''
    if isinstance(v, float) and math.isnan(v):
        return ''
    return str(v)


def _sport_key(v: Any) -> str:
    s = _s(v).strip().upper()
    return {'EPL': 'SOCCER', 'NCAAB': 'CBB', 'NCAAF': 'CFB'}.get(s, s)


def _league_key(v: Any) -> str:
    s = _s(v).strip().upper()
    return {'SOCCER': 'EPL', 'NCAAB': 'CBB', 'NCAAF': 'CFB'}.get(s, s)


def _read_csv(path: Path) -> Tuple[List[str], List[Dict[str, str]]]:
    if not path.is_file():
        return [], []
    with open(path, newline='', encoding='utf-8') as f:
        rd = csv.DictReader(f)
        return list(rd.fieldnames or []), list(rd)


def _write_csv(path: Path, fields: List[str], rows: List[Dict[str, Any]]) -> None:
    tmp = path.with_name(path.name + '.phase1.tmp')
    with open(tmp, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator='\n', extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def _row_key(r: Dict[str, Any]) -> Tuple[str, str]:
    e = _s(r.get('event_id')).strip()
    if e.endswith('.0') and e[:-2].isdigit():
        e = e[:-2]
    return _sport_key(r.get('sport')), e


# ---------------------------------------------------------------------------
# Item 1: Proven-only totals (>= 52.4% backtest hit rate)
# ---------------------------------------------------------------------------

def parse_backtest_hit(txt: Any) -> Optional[float]:
    s = _s(txt).strip()
    if not s:
        return None
    m = re.search(r'(\d+(?:\.\d+)?)\s*%', s)
    if m:
        return _f(m.group(1))
    val = _f(s)
    if val is not None:
        return val * 100.0 if val <= 1.0 else val
    return None


def evaluate_total(row: Dict[str, Any]) -> Tuple[bool, str, Optional[float]]:
    raw = _s(row.get('raw_over_under_pick') or row.get('over_under_pick')).strip()
    low = raw.lower()
    if not raw or low in ('nan', 'none', 'no market total', 'pass', '—', '-'):
        return False, raw, None
    if low.startswith('no play'):
        pct = parse_backtest_hit(row.get('ou_tier_backtest_hit'))
        return False, raw, pct
    pct = parse_backtest_hit(row.get('ou_tier_backtest_hit'))
    if pct is not None and pct >= PROVEN_TOTAL_MIN_HIT - 1e-9:
        return True, raw, pct
    if pct is not None:
        pct_str = f'{pct:.1f}%' if abs(pct - round(pct)) > 1e-6 else f'{pct:.0f}%'
        return False, f'no play (tier unproven: {pct_str})', pct
    return False, 'no play (tier unproven)', None


# ---------------------------------------------------------------------------
# Item 7: Benched losing segments (>= 30 graded picks & < 52.4%)
# ---------------------------------------------------------------------------

def benched_segments(root: Path = ROOT) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """Return {(SPORT, market): {w, l, n, pct, source, label}} for segments with n>=30 and pct<52.4."""
    root = Path(root)
    candidates: Dict[Tuple[str, str], Dict[str, Any]] = {}

    rl_path = root / 'data' / 'record_ledger.json'
    if rl_path.is_file():
        try:
            rl = json.loads(rl_path.read_text(encoding='utf-8'))
            seg: Dict[str, List[int]] = {}
            for r in rl.get('records', []):
                res = _s(r.get('result')).lower()
                if res not in ('win', 'loss'):
                    continue
                sp = _sport_key(r.get('sport'))
                seg.setdefault(sp, [0, 0])
                seg[sp][0 if res == 'win' else 1] += 1
            for sp, (w, l) in seg.items():
                n = w + l
                pct = round(100.0 * w / n, 1) if n else 0.0
                candidates[(sp, 'winner')] = {
                    'sport': sp, 'market': 'winner', 'w': w, 'l': l, 'n': n, 'pct': pct,
                    'source': 'prospective ledger',
                    'label': f'{sp} ML ({w}–{l}, {pct:.1f}%)',
                }
        except Exception:
            pass

    gl_path = root / 'data' / 'graded_picks_log_record.csv'
    if gl_path.is_file():
        try:
            _, rows = _read_csv(gl_path)
            for r in rows:
                lg = _sport_key(r.get('league'))
                mk = _s(r.get('market')).strip().lower()
                cf = _s(r.get('confidence')).strip()
                if lg == 'ALL' or cf != 'ALL' or mk not in ('ou', 'winner'):
                    continue
                market = 'total' if mk == 'ou' else 'winner'
                w, l = int(_f(r.get('won')) or 0), int(_f(r.get('lost')) or 0)
                n = w + l
                pct = round(100.0 * w / n, 1) if n else 0.0
                if (lg, market) not in candidates or (market == 'total' and n > candidates[(lg, market)]['n']):
                    candidates[(lg, market)] = {
                        'sport': lg, 'market': market, 'w': w, 'l': l, 'n': n, 'pct': pct,
                        'source': 'daily picks tracker',
                        'label': f'{lg} {"O/U" if market == "total" else "ML"} ({w}–{l}, {pct:.1f}%)',
                    }
        except Exception:
            pass

    clv_path = root / 'data' / 'clv_summary.json'
    if clv_path.is_file():
        try:
            clv = json.loads(clv_path.read_text(encoding='utf-8'))
            seg2: Dict[Tuple[str, str], List[int]] = {}
            for r in clv.get('records', []):
                res = _s(r.get('result')).lower()
                if res not in ('win', 'loss'):
                    continue
                sp = _sport_key(r.get('sport'))
                tp = _s(r.get('type')).lower()
                market = 'total' if tp in ('total', 'ou', 'over_under') else ('winner' if tp == 'winner' else tp)
                if market not in ('winner', 'total'):
                    continue
                seg2.setdefault((sp, market), [0, 0])
                seg2[(sp, market)][0 if res == 'win' else 1] += 1
            for (sp, market), (w, l) in seg2.items():
                n = w + l
                pct = round(100.0 * w / n, 1) if n else 0.0
                prev = candidates.get((sp, market))
                if market == 'total' and (prev is None or n > prev['n']):
                    candidates[(sp, market)] = {
                        'sport': sp, 'market': market, 'w': w, 'l': l, 'n': n, 'pct': pct,
                        'source': 'settled totals audit',
                        'label': f'{sp} O/U ({w}–{l}, {pct:.1f}%)',
                    }
        except Exception:
            pass

    return {
        k: v for k, v in candidates.items()
        if v['n'] >= BENCH_MIN_PICKS and v['pct'] < BENCH_MIN_PCT
    }


def is_benched(sport: Any, market: str = 'winner', segs: Optional[Dict[Tuple[str, str], Dict[str, Any]]] = None) -> Tuple[bool, Optional[Dict[str, Any]]]:
    if segs is None:
        segs = benched_segments()
    info = segs.get((_sport_key(sport), market))
    return (info is not None), info


# ---------------------------------------------------------------------------
# Item 5: Strict +3% edge rule (edge >= +3 pts, not market-disagree, not benched)
# ---------------------------------------------------------------------------

def row_edge_pts(row: Dict[str, Any]) -> Optional[float]:
    from qiso.market_disagree import market_for_pick
    p = _f(row.get('pick_prob'))
    m = market_for_pick(row)
    if p is not None and m is not None:
        return round((p - m) * 100.0, 2)
    diff = _f(row.get('model_minus_novig'))
    if diff is not None:
        return round(diff * 100.0, 2) if abs(diff) <= 1.0 else round(diff, 2)
    return None


def apply_phase1_row(row: Dict[str, Any], segs: Optional[Dict[Tuple[str, str], Dict[str, Any]]] = None) -> Dict[str, Any]:
    from qiso.market_disagree import warning as md_warning, apply_row as md_apply
    out = dict(row)
    if 'raw_pick_prob' in out or 'raw_model_minus_novig' in out:
        from qiso.adjusted_edges import recompute_row
        if 'raw_pick_prob' in out:
            out = md_apply(recompute_row(out))
        else:
            out = recompute_row(out)
    raw_ou = _s(out.get('raw_over_under_pick') or out.get('over_under_pick')).strip()
    if raw_ou and not raw_ou.lower().startswith('no play'):
        out['raw_over_under_pick'] = raw_ou
    proven, display_ou, _ = evaluate_total(out)
    if 'over_under_pick' in out or display_ou:
        out['over_under_pick'] = display_ou
    out['ou_proven'] = bool(proven)

    benched_w, binfo_w = is_benched(out.get('sport'), 'winner', segs)
    benched_t, _ = is_benched(out.get('sport'), 'total', segs)
    out['benched_segment'] = bool(benched_w)
    out['benched_reason'] = binfo_w['label'] if binfo_w else ''
    out['benched_total_segment'] = bool(benched_t)

    md_flag, _ = md_warning(out)
    edge_pts = row_edge_pts(out)
    passes = (edge_pts is not None and edge_pts >= MIN_EDGE_PTS - 1e-9 and not md_flag and not benched_w)
    if not passes:
        if 'edge_gate_passed' in out:
            out['edge_gate_passed'] = False
        if 'edge_gate_reason' in out:
            if md_flag:
                out['edge_gate_reason'] = 'market_disagree'
            elif benched_w:
                out['edge_gate_reason'] = 'benched_segment'
            else:
                out['edge_gate_reason'] = 'below_3pt_edge'
        if md_flag or benched_w:
            if 'pick_weight' in out:
                out['pick_weight'] = 0.0
            if 'suggested_stake' in out:
                out['suggested_stake'] = 0.0
            if 'bankroll_action' in out:
                out['bankroll_action'] = 'skip'
            if 'bankroll_reason' in out:
                out['bankroll_reason'] = 'market_disagree' if md_flag else 'benched_segment'
    return out


from qiso.adjusted_edges import SAVE as _EDGE_SAVE, GATE as _EDGE_GATE
EDGE_COLS = list(dict.fromkeys(
    ['model_minus_novig', 'model_minus_market', 'market_novig_pick', 'market_ask_pick', 'kalshi_ticker',
     'market_disagree_flag', 'market_disagree_reason', 'market_disagree_previous_gate']
    + ['raw_' + c for c in _EDGE_SAVE]
))


def apply_phase1_frame(df: Any) -> Any:
    import pandas as pd
    if df.empty:
        return df
    segs = benched_segments()
    records = [apply_phase1_row(r, segs=segs) for r in df.to_dict('records')]
    res = df.copy()
    new_cols = [
        'raw_over_under_pick', 'over_under_pick', 'ou_proven',
        *EDGE_COLS,
        'benched_segment', 'benched_reason', 'benched_total_segment',
        'edge_gate_passed', 'edge_gate_reason',
        'pick_weight', 'suggested_stake', 'bankroll_action', 'bankroll_reason',
    ]
    for c in new_cols:
        if c in df.columns or c in ('raw_over_under_pick', 'ou_proven', 'benched_segment', 'benched_reason', 'benched_total_segment') or (c in EDGE_COLS and any(c in r for r in records)):
            res[c] = pd.Series([r.get(c) for r in records], index=df.index, dtype=object)
    for bc in ('ou_proven', 'benched_segment', 'benched_total_segment'):
        if bc in res.columns:
            res[bc] = res[bc].astype(bool)
    if 'edge_gate_passed' in res.columns:
        vals = list(res['edge_gate_passed'])
        if all(isinstance(v, bool) for v in vals):
            res['edge_gate_passed'] = res['edge_gate_passed'].astype(bool)
    for nc in ('pick_weight', 'suggested_stake'):
        if nc in res.columns:
            res[nc] = pd.to_numeric(res[nc], errors='coerce')
    return res


def annotate_file(path: Path, segs: Optional[Dict[Tuple[str, str], Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    fields, rows = _read_csv(Path(path))
    if not rows:
        return []
    segs = segs if segs is not None else benched_segments()
    out_rows = [apply_phase1_row(r, segs=segs) for r in rows]
    new_fields = list(fields)
    for c in ('raw_over_under_pick', 'ou_proven', 'benched_segment', 'benched_reason', 'benched_total_segment'):
        if c not in new_fields:
            new_fields.append(c)
    for r in out_rows:
        for c in EDGE_COLS:
            if c in r and c not in new_fields:
                new_fields.append(c)
    for r in out_rows:
        for c in EDGE_COLS:
            if c in new_fields and r.get(c) is None:
                r[c] = ''
    _write_csv(Path(path), new_fields, out_rows)
    return out_rows


def annotate_day(day: str, picks_dir: Path = PICKS_DIR) -> Dict[str, Any]:
    d = Path(picks_dir)
    segs = benched_segments()
    res: Dict[str, Any] = {}
    base = d / f'picks-{day}.csv'
    if base.exists():
        rows = annotate_file(base, segs=segs)
        res[base.name] = {
            'unproven_totals': sum(1 for r in rows if _s(r.get('over_under_pick')).startswith('no play')),
            'benched_rows': sum(1 for r in rows if r.get('benched_segment')),
            'edge_passed': sum(1 for r in rows if r.get('edge_gate_passed') is True or _s(r.get('edge_gate_passed')).lower() == 'true'),
        }
        v2 = d / f'picks-v2-{day}.csv'
        if v2.exists():
            from qiso.market_disagree import annotate_v2
            annotate_v2(base, v2)
    return res


# ---------------------------------------------------------------------------
# Item 6: CLV Tracking (pick-time + closing pre-start line) & /record Summary
# ---------------------------------------------------------------------------

def record_clv_snapshots(day: str, picks_dir: Path = PICKS_DIR, log_path: Path = CLV_LOG_PATH) -> Dict[str, Any]:
    """Capture pick-time and latest pre-start (closing) market lines into data/clv_line_log.json."""
    from qiso.market_disagree import market_for_pick
    base = Path(picks_dir) / f'picks-{day}.csv'
    _, rows = _read_csv(base)
    if not rows:
        return {'day': day, 'created': 0, 'updated': 0, 'total_logged': 0}

    log_path = Path(log_path)
    if log_path.is_file():
        try:
            store = json.loads(log_path.read_text(encoding='utf-8'))
        except Exception:
            store = {'schema': 1, 'picks': {}}
    else:
        store = {'schema': 1, 'picks': {}}
    picks = store.setdefault('picks', {})

    now_utc = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    created = updated = 0
    for r in rows:
        sp, eid = _row_key(r)
        if not eid:
            continue
        nv = market_for_pick(r)
        ms = _f(r.get('market_home_spread'))
        mt = _f(r.get('market_total'))
        if nv is None and ms is None and mt is None:
            continue
        key = f'{day}:{sp}:{eid}'
        state = _s(r.get('game_state')).lower()
        is_pre = state in ('', 'pre', 'scheduled')
        obs = _s(r.get('market_observed_utc')) or now_utc
        entry = picks.get(key)
        if entry is None:
            entry = {
                'as_of': day, 'sport': sp, 'event_id': eid,
                'away': _s(r.get('away')), 'home': _s(r.get('home')),
                'start_pt': _s(r.get('start_pt')),
                'pick': _s(r.get('pick')),
                'pick_prob': _f(r.get('pick_prob')),
                'pick_time_novig': round(nv, 4) if nv is not None else None,
                'pick_time_home_spread': ms,
                'pick_time_total': mt,
                'pick_time_utc': obs,
                'closing_novig': round(nv, 4) if nv is not None else None,
                'closing_home_spread': ms,
                'closing_total': mt,
                'closing_utc': obs,
                'snapshots': 1,
                'clv_prob_pts': 0.0 if nv is not None else None,
            }
            picks[key] = entry
            created += 1
        elif is_pre:
            if nv is not None:
                entry['closing_novig'] = round(nv, 4)
                if entry.get('pick_time_novig') is not None:
                    entry['clv_prob_pts'] = round((nv - float(entry['pick_time_novig'])) * 100.0, 2)
            if ms is not None:
                entry['closing_home_spread'] = ms
            if mt is not None:
                entry['closing_total'] = mt
            entry['closing_utc'] = obs
            entry['snapshots'] = int(entry.get('snapshots') or 1) + 1
            updated += 1

    store['updated_utc'] = now_utc
    log_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = log_path.with_name(log_path.name + '.tmp')
    tmp.write_text(json.dumps(store, indent=2), encoding='utf-8')
    os.replace(tmp, log_path)
    return {'day': day, 'created': created, 'updated': updated, 'total_logged': len(picks)}


def clv_summary_stats(root: Path = ROOT) -> Dict[str, Any]:
    root = Path(root)
    overall = {'n': 0, 'beat': 0, 'match': 0, 'behind': 0, 'sum_pts': 0.0, 'n_pts': 0}
    by_sport: Dict[str, Dict[str, Any]] = {}
    date_min = date_max = None

    clv_p = root / 'data' / 'clv_summary.json'
    if clv_p.is_file():
        try:
            data = json.loads(clv_p.read_text(encoding='utf-8'))
            for r in data.get('records', []):
                val = _f(r.get('clv'))
                if val is None:
                    continue
                d = _s(r.get('date'))
                if d:
                    date_min = d if date_min is None or d < date_min else date_min
                    date_max = d if date_max is None or d > date_max else date_max
                sp = _sport_key(r.get('sport'))
                st = by_sport.setdefault(sp, {'n': 0, 'beat': 0, 'match': 0, 'behind': 0, 'sum_pts': 0.0, 'n_pts': 0})
                for box in (overall, st):
                    box['n'] += 1
                    if val > 0.05:
                        box['beat'] += 1
                    elif val < -0.05:
                        box['behind'] += 1
                    else:
                        box['match'] += 1
                    if r.get('unit') == 'prob_pts':
                        box['sum_pts'] += val
                        box['n_pts'] += 1
        except Exception:
            pass

    live_tracked = 0
    log_p = root / 'data' / 'clv_line_log.json'
    if log_p.is_file():
        try:
            live_tracked = len(json.loads(log_p.read_text(encoding='utf-8')).get('picks', {}))
        except Exception:
            pass

    def _fin(b: Dict[str, Any]) -> Dict[str, Any]:
        n = b['n']
        return {
            'n': n,
            'beat': b['beat'], 'match': b['match'], 'behind': b['behind'],
            'beat_pct': round(100.0 * b['beat'] / n, 1) if n else 0.0,
            'avg_prob_pts': round(b['sum_pts'] / b['n_pts'], 2) if b['n_pts'] else None,
        }

    return {
        'overall': _fin(overall),
        'by_sport': {sp: _fin(b) for sp, b in sorted(by_sport.items())},
        'date_min': date_min, 'date_max': date_max,
        'live_tracked': live_tracked,
    }


# ---------------------------------------------------------------------------
# Item 9: Single clear Headline Official QISO Record + Secondary Logs
# ---------------------------------------------------------------------------

def record_overview(root: Path = ROOT) -> Dict[str, Any]:
    root = Path(root)
    headline = None
    rl_p = root / 'data' / 'record_ledger.json'
    if rl_p.is_file():
        try:
            rl = json.loads(rl_p.read_text(encoding='utf-8'))
            ov = rl.get('overall') or {}
            headline = {
                'title': 'Official QISO Record',
                'w': int(ov.get('w', 0)), 'l': int(ov.get('l', 0)),
                'n': int(ov.get('n', 0)), 'pct': float(ov.get('pct', 0.0)),
                'first': _s(rl.get('first')), 'last': _s(rl.get('last')),
                'scope': 'Pre-game frozen straight-up winner picks (NFL, NBA, CFB, CBB, NHL & Soccer)',
            }
        except Exception:
            pass

    secondary: List[Dict[str, str]] = []
    gl_p = root / 'data' / 'graded_picks_log_record.csv'
    if gl_p.is_file():
        try:
            _, rows = _read_csv(gl_p)
            idx = {(r['league'], r['market'], r['confidence']): r for r in rows}
            all_r = idx.get(('ALL', 'ALL', 'ALL'))
            ou_r = idx.get(('ALL', 'ou', 'ALL'))
            win_r = idx.get(('ALL', 'winner', 'ALL'))
            if all_r:
                sub = []
                if win_r:
                    sub.append(f"Winners {win_r['won']}–{win_r['lost']} ({win_r['win_pct']}%)")
                if ou_r:
                    sub.append(f"Totals {ou_r['won']}–{ou_r['lost']} ({ou_r['win_pct']}%)")
                secondary.append({
                    'label': 'Daily Picks Tracker (ML + Totals)',
                    'value': f"{all_r['won']}–{all_r['lost']} ({all_r['win_pct']}%)",
                    'detail': ' · '.join(sub) + ' · separate CSV log including unproven totals',
                })
        except Exception:
            pass

    clv_p = root / 'data' / 'clv_summary.json'
    if clv_p.is_file():
        try:
            recs = json.loads(clv_p.read_text(encoding='utf-8')).get('records', [])
            w = sum(1 for r in recs if _s(r.get('result')).lower() == 'win')
            l = sum(1 for r in recs if _s(r.get('result')).lower() == 'loss')
            if w + l:
                secondary.append({
                    'label': 'Public Closing-Line Audit Sample',
                    'value': f'{w:,}–{l:,} ({100.0 * w / (w + l):.1f}%)',
                    'detail': 'Nov 28 – Dec 18, 2026 settled picks matched to public closing lines',
                })
        except Exception:
            pass

    hi_p = root / 'data' / 'human_intuition.json'
    if hi_p.is_file():
        try:
            entries = json.loads(hi_p.read_text(encoding='utf-8')).get('entries', [])
            w = sum(1 for e in entries if _s(e.get('grade') or e.get('result')).lower() == 'win')
            l = sum(1 for e in entries if _s(e.get('grade') or e.get('result')).lower() == 'loss')
            p = sum(1 for e in entries if _s(e.get('grade') or e.get('result')).lower() not in ('win', 'loss', 'push'))
            secondary.append({
                'label': "Peter's Own Slips (Human Intuition)",
                'value': f'{w}–{l}',
                'detail': f'{len(entries)} logged manual slips ({p} pending) · tracked separately from QISO',
            })
        except Exception:
            pass

    return {'headline': headline, 'secondary': secondary}


# ---------------------------------------------------------------------------
# HTML Injectors for /daily and /record (no forbidden files modified)
# ---------------------------------------------------------------------------

def _text(s: str) -> str:
    return html.unescape(re.sub(r'<[^>]+>', '', s or '')).strip()


def load_v2_map(day: str, picks_dir: Path = PICKS_DIR) -> Dict[Tuple[str, str], Dict[str, str]]:
    _, rows = _read_csv(Path(picks_dir) / f'picks-v2-{day}.csv')
    return {_row_key(r): r for r in rows}


def _v2_note_html(raw_pick: str, raw_prob: Optional[float], v2_pick: str) -> str:
    rp = f'{raw_prob:.0%}' if raw_prob is not None else '—'
    if raw_pick and raw_pick != v2_pick:
        txt = f'Raw QISO: {html.escape(raw_pick)} ({rp})'
    else:
        txt = f'Raw QISO: {rp}'
    return f'<div class="v2-raw-note" style="font-size:.76rem;color:#94a3b8;margin-top:2px">{txt}</div>'


def _benched_badge_html(label: str) -> str:
    return (
        '<div class="benched-badge" style="margin-top:4px;font-size:.76rem;color:#fca5a5">'
        '<span style="display:inline-block;padding:1px 6px;border-radius:4px;background:rgba(239,68,68,.18);'
        'border:1px solid rgba(248,113,113,.45);font-weight:700;letter-spacing:.04em">BENCHED</span> '
        f'{html.escape(label)} · logged only, not an edge</div>'
    )


def inject_daily_phase1(doc: str, daily: Optional[Path] = None) -> str:
    """Serve-time Phase 1 display rules on /daily."""
    if 'data-phase1-injected' in doc:
        return doc
    daily_dir = Path(daily) if daily else ROOT / 'reports' / 'daily'
    picks_dir = daily_dir / 'picks'
    m = re.search(r'Slate date:\s*(\d{4}-\d{2}-\d{2})', doc) or re.search(r'data-slate="(\d{4}-\d{2}-\d{2})"', doc)
    if m:
        day = m.group(1)
        path = picks_dir / f'picks-{day}.csv'
    else:
        files = sorted(p for p in picks_dir.glob('picks-*.csv') if re.fullmatch(r'picks-\d{4}-\d{2}-\d{2}\.csv', p.name))
        if not files:
            return doc
        path = files[-1]
        day = path.stem.replace('picks-', '')
    if not path.is_file():
        return doc

    _, rows = _read_csv(path)
    v2_map = load_v2_map(day, picks_dir)
    segs = benched_segments()
    from qiso.market_disagree import warning as md_warning

    by_mu: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for r in rows:
        mu = f'{_s(r.get("away"))} @ {_s(r.get("home"))}'
        v2 = v2_map.get(_row_key(r), {})
        proven, ou_disp, _ = evaluate_total(r)
        b_w, b_w_info = is_benched(r.get('sport'), 'winner', segs)
        b_t, b_t_info = is_benched(r.get('sport'), 'total', segs)
        md_flag, _ = md_warning(r)
        ep = row_edge_pts(r)
        edge_ok = (ep is not None and ep >= MIN_EDGE_PTS - 1e-9 and not md_flag and not b_w)
        by_mu[(_league_key(r.get('sport')), mu)] = {
            'raw_pick': _s(r.get('pick')),
            'raw_prob': _f(r.get('pick_prob')),
            'v2_pick': _s(v2.get('v2_pick')) or _s(r.get('pick')),
            'v2_prob': _f(v2.get('v2_pick_prob')) if _f(v2.get('v2_pick_prob')) is not None else _f(r.get('pick_prob')),
            'has_v2': bool(_s(v2.get('v2_pick'))),
            'ou_proven': proven,
            'ou_disp': ou_disp,
            'mkt_tot': _f(r.get('market_total')),
            'mod_tot': _f(r.get('model_total')),
            'benched_w': b_w,
            'benched_w_label': b_w_info['label'] if b_w_info else '',
            'benched_t': b_t,
            'benched_t_label': b_t_info['label'] if b_t_info else '',
            'edge_ok': edge_ok,
            'edge_pts': ep,
            'md_flag': md_flag,
        }

    edge_counter = {'n': 0, 'total': 0}

    def row_sub(mo: re.Match) -> str:
        row = mo.group(0)
        open_end = row.find('>')
        tag = row[:open_end]
        lg = re.search(r'data-league="([^"]*)"', tag)
        cells = list(re.finditer(r'<td([^>]*)>(.*?)</td>', row, re.S))
        if not lg or len(cells) < 5:
            return row
        mu = _text(re.split(r'<span class="badge unlined"', cells[1].group(2))[0])
        info = by_mu.get((_league_key(lg.group(1)), mu))
        if not info:
            return row

        edge_counter['total'] += 1
        edits = []

        pick_cell = cells[2]
        pick_inner = pick_cell.group(2)
        if info['has_v2'] and 'class="v2-raw-note"' not in pick_inner:
            v2p = html.escape(info['v2_pick'])
            v2pct = f"{info['v2_prob']:.0%}" if info['v2_prob'] is not None else '—'
            pick_inner = re.sub(
                r'<strong>[^<]*</strong>\s*(?:\(\d+%\))?',
                f'<strong>{v2p}</strong> <span style="color:#94a3b8;font-size:.85em">({v2pct} v2)</span>',
                pick_inner, count=1,
            )
            pick_inner += _v2_note_html(info['raw_pick'], info['raw_prob'], info['v2_pick'])
        if not info['md_flag'] and not info['benched_w'] and info['edge_pts'] is not None:
            from qiso.edge_filter import _badge
            pick_inner = re.sub(r'<span class="edge3-badge[^"]*"[^>]*>.*?</span>',
                                lambda _m: _badge(info['edge_pts']), pick_inner, flags=re.S)
        if info['benched_w'] and 'class="benched-badge"' not in pick_inner:
            pick_inner = re.sub(
                r'<span class="edge3-badge[^"]*"[^>]*>.*?</span>',
                '<span class="edge3-badge" title="benched_segment">benched</span>',
                pick_inner, flags=re.S,
            )
            pick_inner += _benched_badge_html(info['benched_w_label'])
        edits.append((pick_cell.start(2), pick_cell.end(2), pick_inner))

        if len(cells) >= 6:
            ou_cell = cells[5]
            ou_txt = info['ou_disp']
            if ou_txt.startswith('no play'):
                new_ou = f'<span class="muted" style="font-size:.84rem">{html.escape(ou_txt)}</span>'
                if info['mod_tot'] is not None and info['mkt_tot'] is not None:
                    new_ou += f'<div class="muted" style="font-size:.75rem">({info["mod_tot"]:.1f} vs {info["mkt_tot"]:.1f})</div>'
                edits.append((ou_cell.start(2), ou_cell.end(2), new_ou))
            elif info['benched_t'] and ou_txt and ou_txt not in ('—', 'no market total'):
                new_ou = ou_cell.group(2) + (
                    f'<div style="font-size:.72rem;color:#fca5a5;margin-top:2px">'
                    f'Benched ({html.escape(info["benched_t_label"])})</div>'
                )
                edits.append((ou_cell.start(2), ou_cell.end(2), new_ou))

        if info['edge_ok']:
            edge_counter['n'] += 1
        new_edge_val = '1' if info['edge_ok'] else '0'
        if 'data-edge3=' in tag:
            newtag = re.sub(r'data-edge3="[01]"', f'data-edge3="{new_edge_val}"', tag)
        else:
            newtag = tag + f' data-edge3="{new_edge_val}"'
        if info['benched_w']:
            newtag = newtag.replace('data-top="1"', 'data-top="0"')
        edits.append((0, open_end, newtag))

        for a, b, val in sorted(edits, reverse=True):
            row = row[:a] + val + row[b:]
        return row

    doc = re.sub(r'<tr\b[^>]*\bdata-league="[^"]*"[^>]*>.*?</tr>', row_sub, doc, flags=re.S)

    def card_sub(mo: re.Match) -> str:
        card = mo.group(0)
        lg = re.search(r'<div class="row-between"><strong>(.*?)</strong>', card, re.S)
        mm = re.search(r'<div class="matchup">(.*?)</div>', card, re.S)
        if not lg or not mm:
            return card
        info = by_mu.get((_league_key(lg.group(1)), _text(mm.group(1))))
        if not info:
            return card
        if info['has_v2'] and 'class="v2-raw-note"' not in card:
            v2p = html.escape(info['v2_pick'])
            v2pct = f"{info['v2_prob']:.0%}" if info['v2_prob'] is not None else '—'
            card = re.sub(
                r'(<div class="pick-call">Pick:\s*)<strong>[^<]*</strong>\s*\([^)]*\)',
                lambda m2: f'{m2.group(1)}<strong>{v2p}</strong> ({v2pct} v2)',
                card, count=1,
            )
            pm = re.search(r'(<div class="pick-call">.*?</div>)', card, re.S)
            if pm:
                card = card[:pm.end()] + _v2_note_html(info['raw_pick'], info['raw_prob'], info['v2_pick']) + card[pm.end():]
        if not info['md_flag'] and not info['benched_w'] and info['edge_pts'] is not None:
            from qiso.edge_filter import _badge
            card = re.sub(r'<span class="edge3-badge[^"]*"[^>]*>.*?</span>',
                          lambda _m: _badge(info['edge_pts']), card, flags=re.S)
            card = re.sub(r'data-edge3="[01]"', f'data-edge3="{1 if info["edge_ok"] else 0}"', card)
        if info['benched_w'] and 'class="benched-badge"' not in card:
            card = card.replace('data-edge3="1"', 'data-edge3="0"')
            pm = re.search(r'(<div class="pick-call">.*?</div>)', card, re.S)
            if pm:
                card = card[:pm.end()] + _benched_badge_html(info['benched_w_label']) + card[pm.end():]
        return card

    doc = re.sub(
        r'<div class="top-card"[^>]*><div class="row-between">.*?<div class="pick-call">.*?</div>'
        r'(?:(?!<div class="top-card"|<h2).)*?<div class="muted">.*?</div>',
        card_sub, doc, flags=re.S,
    )

    if edge_counter['total']:
        doc = re.sub(
            r'(<span class="edge3-note" id="qiso-edge3-count">)(\d+)( of )',
            lambda m2: f"{m2.group(1)}{edge_counter['n']}{m2.group(3)}",
            doc, count=1,
        )
    return doc.replace('<body', '<body data-phase1-injected="1"', 1)


def inject_record_phase1(doc: str, root: Path = ROOT) -> str:
    """Inject single headline Official QISO Record, Secondary Logs, CLV Summary, and Benched Segments on /record."""
    if 'data-record-phase1-injected' in doc:
        return doc
    ov = record_overview(root)
    hl = ov.get('headline')
    sec = ov.get('secondary') or []
    clv = clv_summary_stats(root)
    benched = benched_segments(root)

    hl_html = ''
    if hl:
        hl_html = (
            '<div style="padding:18px 20px;border:2px solid rgba(212,175,55,.75);border-radius:14px;'
            'background:linear-gradient(155deg,rgba(14,24,40,.96),rgba(10,17,28,.92));margin-bottom:14px">'
            '<div style="font-size:.72rem;letter-spacing:.14em;text-transform:uppercase;color:#d4af37;font-weight:700">'
            'OFFICIAL QISO RECORD · PRIMARY HEADLINE</div>'
            f'<div style="font-size:2rem;font-weight:800;color:#fff;margin:4px 0">'
            f'{hl["w"]:,}–{hl["l"]:,} <span style="color:#4ade80">({hl["pct"]:.1f}%)</span></div>'
            f'<div style="font-size:.88rem;color:#cbd5e1">{html.escape(hl["scope"])} · '
            f'{hl["n"]:,} graded games · {html.escape(hl["first"])} to {html.escape(hl["last"])}</div>'
            '</div>'
        )

    sec_cards = ''.join(
        '<div style="padding:10px 12px;border:1px solid rgba(148,163,184,.25);border-radius:10px;background:rgba(15,23,42,.65)">'
        f'<div style="font-size:.68rem;text-transform:uppercase;letter-spacing:.08em;color:#94a3b8;font-weight:700">{html.escape(s["label"])}</div>'
        f'<div style="font-size:1.15rem;font-weight:700;color:#e2e8f0;margin:2px 0">{html.escape(s["value"])}</div>'
        f'<div style="font-size:.76rem;color:#94a3b8">{html.escape(s["detail"])}</div>'
        '</div>'
        for s in sec
    )
    sec_html = (
        '<div style="margin-bottom:16px">'
        '<div style="font-size:.72rem;text-transform:uppercase;letter-spacing:.12em;color:#94a3b8;margin-bottom:8px;font-weight:700">'
        'Secondary &amp; Separate Logs (tracked independently from the Official QISO Record)</div>'
        f'<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px">{sec_cards}</div>'
        '</div>'
    ) if sec else ''

    co = clv['overall']
    avg_txt = f'{co["avg_prob_pts"]:+.2f} prob pts' if co['avg_prob_pts'] is not None else '—'
    sp_rows_list = []
    for sp, b in clv['by_sport'].items():
        ap = f'{b["avg_prob_pts"]:+.2f} pts' if b['avg_prob_pts'] is not None else '—'
        sp_rows_list.append(
            f'<tr><td style="padding:5px 8px;font-weight:700">{html.escape(sp)}</td>'
            f'<td style="padding:5px 8px">{b["n"]}</td>'
            f'<td style="padding:5px 8px;color:#4ade80">{b["beat"]} ({b["beat_pct"]:.1f}%)</td>'
            f'<td style="padding:5px 8px">{b["match"]}</td>'
            f'<td style="padding:5px 8px;color:#fca5a5">{b["behind"]}</td>'
            f'<td style="padding:5px 8px">{ap}</td></tr>'
        )
    sp_rows = ''.join(sp_rows_list)
    clv_html = (
        '<div id="qiso-clv-phase1" style="padding:14px 16px;border:1px solid rgba(56,189,248,.35);border-radius:12px;'
        'background:rgba(12,22,38,.88);margin-bottom:16px">'
        '<div style="font-size:.76rem;text-transform:uppercase;letter-spacing:.1em;color:#7dd3fc;font-weight:700">'
        'Closing Line Value (CLV) Summary</div>'
        f'<div style="font-size:.9rem;color:#e2e8f0;margin:6px 0 10px">'
        f'<strong>{co["beat"]:,} / {co["n"]:,} ({co["beat_pct"]:.1f}%)</strong> beat the closing line · '
        f'Avg CLV: <strong>{avg_txt}</strong> · '
        f'Window: {html.escape(clv["date_min"] or "—")} to {html.escape(clv["date_max"] or "—")} · '
        f'Active pre-game line log: <strong>{clv["live_tracked"]}</strong> picks tracked</div>'
        '<div style="overflow-x:auto"><table style="width:100%;border-collapse:collapse;font-size:.82rem">'
        '<thead><tr style="border-bottom:1px solid rgba(148,163,184,.25);color:#94a3b8;text-align:left">'
        '<th style="padding:5px 8px">League</th><th style="padding:5px 8px">Graded</th>'
        '<th style="padding:5px 8px">Beat Close</th><th style="padding:5px 8px">Matched</th>'
        '<th style="padding:5px 8px">Behind</th><th style="padding:5px 8px">Avg CLV</th></tr></thead>'
        f'<tbody>{sp_rows}</tbody></table></div></div>'
    )

    b_items = ''.join(
        f'<span style="display:inline-block;margin:3px 6px 3px 0;padding:4px 9px;border-radius:999px;'
        f'background:rgba(239,68,68,.16);border:1px solid rgba(248,113,113,.45);color:#fecaca;font-size:.8rem">'
        f'<strong>{html.escape(v["label"])}</strong> · {html.escape(v["source"])}</span>'
        for _, v in sorted(benched.items())
    )
    bench_html = (
        '<div id="qiso-benched-segments" style="padding:12px 16px;border:1px solid rgba(248,113,113,.4);'
        'border-radius:12px;background:rgba(30,12,18,.78);margin-bottom:18px">'
        '<div style="font-size:.76rem;text-transform:uppercase;letter-spacing:.1em;color:#fca5a5;font-weight:700">'
        'Benched Segments (&ge;30 graded picks below 52.4% break-even · display-only, still logged)</div>'
        f'<div style="margin-top:8px">{b_items or "<span style=color:#94a3b8>None currently benched.</span>"}</div>'
        '</div>'
    )

    panel = (
        '<section id="qiso-phase1-record-panel" style="max-width:1160px;margin:16px auto 0;padding:0 20px">'
        f'{hl_html}{sec_html}{clv_html}{bench_html}</section>'
    )
    if '<main' in doc:
        doc = re.sub(r'(<main\b[^>]*>)', lambda m2: m2.group(1) + panel, doc, count=1)
    elif '<h1' in doc:
        doc = doc.replace('<h1', panel + '<h1', 1)
    else:
        doc = doc + panel
    return doc.replace('<body', '<body data-record-phase1-injected="1"', 1)

"""Recompute edges and the base edge gate from the current (injury-adjusted) pick probability.

Original, pre-injury values are kept in raw_* columns. Every run starts from those raw values,
so reapplying this module does not accumulate changes.
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GATE = ('edge_gate_passed', 'edge_gate_reason', 'pick_weight', 'suggested_stake', 'bankroll_action', 'bankroll_reason')
SAVE = ('market_novig_pick', 'model_minus_novig', 'market_ask_pick', 'model_minus_market', 'kalshi_ticker') + GATE
BACKUP = 'market_disagree_previous_gate'
_cache = {}


def f(v):
    try:
        if v is None or isinstance(v, bool):
            return None
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def s(v):
    if v is None:
        return ''
    if isinstance(v, float) and math.isnan(v):
        return ''
    return str(v)


def clean(v):
    if hasattr(v, 'item'):
        try:
            v = v.item()
        except Exception:
            pass
    if isinstance(v, float) and math.isnan(v):
        return None
    return v


def truth(v):
    return s(v).strip().lower() in ('true', '1', '1.0')


def implied(odds):
    x = f(odds)
    if x is None or x == 0:
        return None
    return 100.0 / (x + 100.0) if x > 0 else -x / (-x + 100.0)


def side(r, pick):
    if pick and pick == s(r.get('home')):
        return 'home'
    if pick and pick == s(r.get('away')):
        return 'away'
    return None


def odds_for(r, pick):
    sd = side(r, pick)
    return f(r.get(f'market_ml_{sd}')) if sd else None


def original_market(r):
    key = 'raw_market_novig_pick' if 'raw_market_novig_pick' in r else 'market_novig_pick'
    return f(r.get(key))


def quotes(day, picks_dir=None):
    dirs = []
    if picks_dir:
        dirs.append(Path(picks_dir))
    dirs.append(ROOT / 'reports/daily/picks')
    for d in dirs:
        p = d / f'kalshi_asks-{day}.csv'
        if p.is_file():
            st = p.stat()
            k = (str(p), st.st_mtime_ns, st.st_size)
            if k not in _cache:
                with p.open(newline='', encoding='utf-8') as fh:
                    data = {}
                    for a in csv.DictReader(fh):
                        data[(s(a.get('sport')).lower(), s(a.get('event_id')), s(a.get('selection')))] = a
                _cache[k] = data
            return _cache[k]
    return {}


def ask_for_current(r, picks_dir=None):
    """(ask, ticker) for the current pick."""
    pick = s(r.get('pick'))
    raw_pick = s(r.get('raw_pick')) or pick
    base_ask = r.get('raw_market_ask_pick') if 'raw_market_ask_pick' in r else r.get('market_ask_pick')
    base_tick = r.get('raw_kalshi_ticker') if 'raw_kalshi_ticker' in r else r.get('kalshi_ticker')
    if pick == raw_pick:
        return f(base_ask), clean(base_tick)
    sd = side(r, pick)
    eid = s(r.get('event_id'))
    if eid.endswith('.0'):
        eid = eid[:-2]
    if sd:
        q = quotes(s(r.get('as_of')), picks_dir).get((s(r.get('sport')).lower(), eid, f'{sd}_win'))
        if q and f(q.get('yes_ask')) is not None:
            return f(q.get('yes_ask')), q.get('ticker') or ''
    return None, ''


def current_market(r):
    """Market no-vig probability for the current pick; reads both old and corrected rows."""
    from qiso.market_disagree import market_for_pick
    if 'raw_market_novig_pick' not in r:
        return market_for_pick(r)
    tmp = dict(r)
    tmp.pop('raw_market_novig_pick', None)
    tmp['market_novig_pick'] = r.get('raw_market_novig_pick')
    return market_for_pick(tmp)


def market_edge(r, picks_dir=None):
    p = f(r.get('pick_prob'))
    if p is None:
        return None
    ask, _ = ask_for_current(r, picks_dir)
    return round(p - ask, 4) if ask is not None else None


def _bankroll(r, pick, p, m):
    from qiso.bankroll_manager import BankrollManager
    conf = 'High' if p >= 0.72 else ('Med' if p >= 0.60 else 'Low')
    d = BankrollManager(log_path=None).size_bet(
        game=f"{s(r.get('away'))} @ {s(r.get('home'))}", pick=pick, model_prob=p,
        market_prob=m, odds=odds_for(r, pick), confidence=conf, log=False)
    return d


def recompute_row(r, picks_dir=None):
    """Return a copy with edges (and, after injury adjustment, base gate) recalculated."""
    out = dict(r)
    p = f(out.get('pick_prob'))
    if p is None:
        return out

    # Initial export: raw columns do not exist yet. Save the original export values.
    initial = 'raw_pick_prob' not in out
    for c in SAVE:
        if c in out and 'raw_' + c not in out:
            val = clean(out.get(c))
            prev = s(out.get(BACKUP))
            if c in GATE and prev:
                try:
                    saved = json.loads(prev)
                    if isinstance(saved, dict) and c in saved:
                        val = saved[c]
                except ValueError:
                    pass
            out['raw_' + c] = val

    pick = s(out.get('pick'))
    raw_pick = s(out.get('raw_pick')) or pick
    raw_p = f(out.get('raw_pick_prob'))
    if raw_p is None:
        raw_p = p
    changed = (pick != raw_pick or abs(p - raw_p) > 1e-9)
    m0 = original_market(out)
    m = current_market(out)

    if 'model_minus_novig' in out:
        if not changed and f(out.get('raw_model_minus_novig')) is not None:
            out['model_minus_novig'] = f(out.get('raw_model_minus_novig'))
        elif m is not None and p is not None:
            out['model_minus_novig'] = round(p - m, 4)
        else:
            out['model_minus_novig'] = clean(out.get('raw_model_minus_novig'))
    if 'market_novig_pick' in out:
        if pick != raw_pick and m is not None:
            out['market_novig_pick'] = round(m, 4)
        else:
            out['market_novig_pick'] = clean(out.get('raw_market_novig_pick')) if 'raw_market_novig_pick' in out else clean(out.get('market_novig_pick'))

    if 'model_minus_market' in out:
        ask, tick = ask_for_current(out, picks_dir)
        if pick != raw_pick:
            if 'market_ask_pick' in out:
                out['market_ask_pick'] = ask
            if 'kalshi_ticker' in out:
                out['kalshi_ticker'] = tick
        else:
            if 'market_ask_pick' in out and 'raw_market_ask_pick' in out:
                out['market_ask_pick'] = clean(out.get('raw_market_ask_pick'))
            if 'kalshi_ticker' in out and 'raw_kalshi_ticker' in out:
                out['kalshi_ticker'] = clean(out.get('raw_kalshi_ticker'))
        if not changed and f(out.get('raw_model_minus_market')) is not None:
            out['model_minus_market'] = f(out.get('raw_model_minus_market'))
        else:
            out['model_minus_market'] = round(p - ask, 4) if ask is not None else None

    if initial or 'edge_gate_passed' not in out:
        return out

    from qiso.edge_gate import evaluate_pick_gate
    sport = s(out.get('sport')).lower()
    raw_gate = evaluate_pick_gate(sport, raw_p, m0, odds_for(out, raw_pick))
    new_gate = evaluate_pick_gate(sport, p, m, odds_for(out, pick))
    active = s(out.get('sport_status') or 'active') == 'active'

    saved_reason = s(out.get('raw_edge_gate_reason'))
    # Rows written before this fix may already have had their gate overwritten by phase 1.
    known = saved_reason in ('market_edge_passed', 'insufficient_edge', 'heavy_favorite_capped', 'no_market_line')

    if not changed:
        if known:
            for c in GATE:
                if c in out:
                    out[c] = clean(out.get('raw_' + c))
            out['edge_gate_passed'] = truth(out.get('raw_edge_gate_passed'))
        else:
            out['edge_gate_passed'] = bool(raw_gate.passed)
            out['edge_gate_reason'] = raw_gate.reason
    else:
        out['edge_gate_passed'] = bool(new_gate.passed)
        out['edge_gate_reason'] = new_gate.reason
        if 'pick_weight' in out:
            w0 = f(out.get('raw_pick_weight'))
            if not active:
                out['pick_weight'] = 0.0
            elif w0 is not None and w0 > 0 and raw_p > 0 and raw_gate.weight_multiplier:
                sp_mult = w0 / (raw_p * raw_gate.weight_multiplier)
                out['pick_weight'] = round(p * sp_mult * new_gate.weight_multiplier, 4)
            elif w0 == 0 and active and s(out.get('raw_edge_gate_reason')) in ('below_3pt_edge', 'benched_segment'):
                out['pick_weight'] = round(p * new_gate.weight_multiplier, 4)
        if any(c in out for c in ('suggested_stake', 'bankroll_action', 'bankroll_reason')):
            d = _bankroll(out, pick, p, m)
            vals = {
                'suggested_stake': 0.0 if not active else d.stake,
                'bankroll_action': 'skip' if not active else d.action,
                'bankroll_reason': 'sport_quarantined' if not active else d.reason,
            }
            for c, v in vals.items():
                if c in out:
                    out[c] = v
    # The following market-disagreement step must save this recalculated baseline.
    if BACKUP in out:
        out[BACKUP] = ''
    return out


def apply_frame(df, picks_dir=None):
    import pandas as pd
    if df.empty or 'pick_prob' not in df.columns:
        return df
    records = [recompute_row(r, picks_dir=picks_dir) for r in df.to_dict('records')]
    res = df.copy()
    columns = [c for c in ('model_minus_novig', 'model_minus_market', 'market_novig_pick',
                           'market_ask_pick', 'kalshi_ticker') + GATE + (BACKUP,)]
    columns += ['raw_' + c for c in SAVE]
    for c in columns:
        if not any(c in r for r in records):
            continue
        vals = [r.get(c) for r in records]
        if c in res.columns:
            old = res[c].tolist()
            same = True
            for a, b in zip(old, vals):
                a, b = clean(a), clean(b)
                if a == b:
                    continue
                if (a is None and b == '') or (b is None and a == ''):
                    continue
                same = False
                break
            if same:
                continue
        ser = pd.Series(vals, index=df.index, dtype=object)
        if c in ('model_minus_novig', 'model_minus_market', 'market_novig_pick', 'market_ask_pick',
                 'raw_model_minus_novig', 'raw_model_minus_market', 'raw_market_novig_pick', 'raw_market_ask_pick',
                 'pick_weight', 'suggested_stake', 'raw_pick_weight', 'raw_suggested_stake'):
            ser = pd.to_numeric(ser, errors='coerce')
        elif c == 'edge_gate_passed':
            ser = ser.map(truth).astype(bool)
        res[c] = ser
    return res


def annotate_file(path):
    from qiso.market_disagree import _read, _write
    path = Path(path)
    fields, rows = _read(path)
    if not rows:
        return rows
    out = [recompute_row(r, picks_dir=path.parent) for r in rows]
    new = list(fields)
    for r in out:
        for c in r:
            if c not in new:
                new.append(c)
    # Never create a missing backup column through recomputation.
    for r in out:
        for c in new:
            if r.get(c) is None:
                r[c] = ''
    _write(path, new, out)
    return out


def home_market(r):
    """Home no-vig probability using the side that the stored market value refers to."""
    cur = current_market(r)
    if cur is None:
        return None
    sd = side(r, s(r.get('pick')))
    if sd == 'home':
        return cur
    if sd == 'away':
        return 1.0 - cur
    return None

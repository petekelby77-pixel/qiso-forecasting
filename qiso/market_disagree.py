"""Market-disagreement warning for daily QISO picks.

Flag when |QISO win probability for the current pick - market no-vig probability| > 15 points,
or |model home spread - market home spread| > 7 points. Each comparison requires its market line.
Pick and probability columns are never changed.
"""
import csv
import html
import json
import math
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PICKS_DIR = ROOT / 'reports' / 'daily' / 'picks'
PROB_LIMIT = 0.15
SPREAD_LIMIT = 7.0
GATE_VALUES = {
    'edge_gate_passed': False,
    'edge_gate_reason': 'market_disagree',
    'pick_weight': 0.0,
    'suggested_stake': 0.0,
    'bankroll_action': 'skip',
    'bankroll_reason': 'market_disagree',
}
BACKUP = 'market_disagree_previous_gate'


def _f(v):
    try:
        if v is None or isinstance(v, bool):
            return None
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _s(v):
    if v is None:
        return ''
    if isinstance(v, float) and math.isnan(v):
        return ''
    return str(v)


def _implied(odds):
    x = _f(odds)
    if x is None or x == 0:
        return None
    return 100.0 / (x + 100.0) if x > 0 else -x / (-x + 100.0)


def market_for_pick(r):
    """No-vig market probability for the current pick.

    Injury adjustment can flip the pick without changing market_novig_pick, which still refers to
    the original (raw_pick) side. Align the market probability with the current pick in that case.
    """
    pick, home, away = _s(r.get('pick')), _s(r.get('home')), _s(r.get('away'))
    nv = _f(r.get('market_novig_pick'))
    if 'raw_market_novig_pick' in r and nv is not None:
        return nv
    soccer = _s(r.get('sport')).lower() in ('soccer', 'epl')
    if nv is None:
        mh = _f(r.get('p_mkt_home'))
        if mh is not None and not soccer:
            if pick == home:
                return mh
            if pick == away:
                return 1.0 - mh
        return None
    raw = _s(r.get('raw_pick'))
    if raw and pick and raw != pick and not soccer:
        h, a = _implied(r.get('market_ml_home')), _implied(r.get('market_ml_away'))
        if h is not None and a is not None and pick in (home, away):
            return (h if pick == home else a) / (h + a)
        if {raw, pick} == {home, away}:
            return 1.0 - nv
    return nv


def evaluate(r):
    """Return (flag, reason) for one picks row."""
    p = _f(r.get('pick_prob'))
    if p is None:
        pick = _s(r.get('pick'))
        if pick and pick == _s(r.get('home')):
            p = _f(r.get('p_home'))
        elif pick and pick == _s(r.get('away')):
            ah = _f(r.get('p_away'))
            ph = _f(r.get('p_home'))
            p = ah if ah is not None else (1.0 - ph if ph is not None else None)
    m = market_for_pick(r)
    parts = []
    flagged = False
    if p is not None and m is not None:
        d = p - m
        if abs(d) > PROB_LIMIT + 1e-9:
            flagged = True
        pts = d * 100.0
        signed = f'{pts:.0f}'.replace('-', '−')
        if pts >= 0:
            signed = '+' + signed
        prob_txt = f'QISO {p:.0%} vs market {m:.0%} ({signed} pts)'
    else:
        prob_txt = ''
    ms, ks = _f(r.get('model_home_spread')), _f(r.get('market_home_spread'))
    gap = abs(ms - ks) if ms is not None and ks is not None else None
    if gap is not None and gap > SPREAD_LIMIT + 1e-9:
        flagged = True
    if not flagged:
        return False, ''
    if prob_txt:
        parts.append(prob_txt)
    if gap is not None:
        parts.append(f'spread gap {gap:.1f}')
    return True, '; '.join(parts)


def warning(r):
    """(flag, reason) to display, using stored flags or computing them for older CSVs."""
    if 'raw_pick_prob' in r and 'market_novig_pick' in r:
        return evaluate(r)
    if 'market_disagree_flag' in r:
        v = _s(r.get('market_disagree_flag')).strip().lower()
        if v in ('true', '1', '1.0'):
            return True, _s(r.get('market_disagree_reason'))
        if v in ('false', '0', '0.0'):
            return False, ''
    return evaluate(r)


def badge_html(r):
    flagged, reason = warning(r)
    if not flagged:
        return ''
    return warning_html(reason)


def warning_html(reason):
    return ('<div class="market-disagree" style="margin-top:5px;font-size:.82rem;line-height:1.35;'
            'white-space:normal;max-width:360px">'
            '<strong style="color:#fcd34d">⚠ Market disagrees</strong>'
            f'<span style="color:#fde68a"> — {html.escape(reason)} · Caution, no edge</span></div>')


def _clean(v):
    if v is None:
        return None
    if hasattr(v, 'item'):
        try:
            v = v.item()
        except Exception:
            pass
    if isinstance(v, float) and math.isnan(v):
        return None
    return v


def apply_row(r):
    """Return a copy with warning columns and suppressed edge fields when flagged."""
    out = dict(r)
    prev = _s(out.get(BACKUP))
    if prev:
        try:
            saved = json.loads(prev)
            if isinstance(saved, dict):
                for k, v in saved.items():
                    if k in GATE_VALUES:
                        out[k] = v
        except ValueError:
            pass
    flag, reason = evaluate(out)
    out['market_disagree_flag'] = bool(flag)
    out['market_disagree_reason'] = reason
    if flag:
        present = [k for k in GATE_VALUES if k in out]
        if present:
            out[BACKUP] = json.dumps({k: _clean(out.get(k)) for k in present})
            for k in present:
                out[k] = GATE_VALUES[k]
        else:
            out[BACKUP] = ''
    else:
        out[BACKUP] = ''
    return out


def apply_frame(df):
    """Annotate a pandas DataFrame before it is ranked and written."""
    import pandas as pd
    if df.empty:
        return df
    records = [apply_row(r) for r in df.to_dict('records')]
    out = pd.DataFrame(records, index=df.index)
    # Preserve original column order and dtypes of untouched columns.
    res = df.copy()
    for c in out.columns:
        if c in ('market_disagree_flag', 'market_disagree_reason', BACKUP) or c in GATE_VALUES:
            res[c] = pd.Series([r.get(c) for r in records], index=df.index, dtype=object)
    if 'edge_gate_passed' in res.columns:
        vals = list(res['edge_gate_passed'])
        if all(isinstance(v, (bool,)) for v in vals):
            res['edge_gate_passed'] = res['edge_gate_passed'].astype(bool)
    if 'market_disagree_flag' in res.columns:
        res['market_disagree_flag'] = res['market_disagree_flag'].astype(bool)
    for c in ('pick_weight', 'suggested_stake'):
        if c in res.columns:
            res[c] = pd.to_numeric(res[c], errors='coerce')
    res = res.drop(columns=[BACKUP], errors='ignore').assign(**{BACKUP: res[BACKUP]})
    return res


def _read(path):
    with open(path, newline='', encoding='utf-8') as f:
        rd = csv.DictReader(f)
        return list(rd.fieldnames or []), list(rd)


def _write(path, fields, rows):
    path = Path(path)
    tmp = path.with_name(path.name + '.market-disagree.tmp')
    with open(tmp, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def annotate_file(path):
    fields, rows = _read(path)
    if not rows:
        return rows
    rows = [apply_row(r) for r in rows]
    new = list(fields)
    needed = ['market_disagree_flag', 'market_disagree_reason']
    if any(r.get(BACKUP) for r in rows) or BACKUP in fields:
        needed.append(BACKUP)
    for c in needed:
        if c not in new:
            new.append(c)
    if BACKUP in new:
        for r in rows:
            r.setdefault(BACKUP, '')
    else:
        for r in rows:
            r.pop(BACKUP, None)
    _write(path, new, rows)
    return rows


def _key(r):
    e = _s(r.get('event_id')).strip()
    if e.endswith('.0') and e[:-2].isdigit():
        e = e[:-2]
    return _s(r.get('sport')).strip().lower(), e


def _v2_home_market(b):
    if _s(b.get('sport')).lower() in ('soccer', 'epl'):
        return None
    from qiso.adjusted_edges import home_market
    return home_market(b)


def annotate_v2(base_path, v2_path):
    """Carry the unshrunk QISO warning into v2, which otherwise drops these columns.

    v2 probabilities are shrunk toward the market, so using them would hide the disagreement
    this warning is meant to catch.
    """
    base_path, v2_path = Path(base_path), Path(v2_path)
    base = {}
    if base_path.exists():
        _, brow = _read(base_path)
        base = {_key(r): r for r in brow}
    fields, rows = _read(v2_path)
    if not rows:
        return rows
    for r in rows:
        b = base.get(_key(r))
        flag, reason = warning(b) if b is not None else evaluate(r)
        r['market_disagree_flag'] = bool(flag)
        r['market_disagree_reason'] = reason
        for k, v in GATE_VALUES.items():
            if b is not None and k in b:
                r[k] = b[k]
            elif flag:
                r[k] = v
            else:
                r[k] = r.get(k, '')
        if flag:
            r.update(GATE_VALUES)
        if b is not None:
            for k in ('market_novig_pick', 'model_minus_novig', 'model_minus_market', 'market_ask_pick'):
                if k in b:
                    r[k] = b[k]
            mh, vp = _f(r.get('p_mkt_home')), _f(r.get('v2_pick_prob'))
            aligned_home = _v2_home_market(b)
            if aligned_home is not None:
                mh = aligned_home
                r['p_mkt_home'] = mh
            vm = mh if _s(r.get('v2_pick')) == _s(r.get('home')) else (
                1.0 - mh if mh is not None and _s(r.get('v2_pick')) == _s(r.get('away')) else None)
            r['v2_model_minus_novig'] = round(vp - vm, 4) if vp is not None and vm is not None else ''
    extra = ('market_novig_pick', 'model_minus_novig', 'model_minus_market', 'market_ask_pick', 'v2_model_minus_novig')
    for c in list(extra):
        if c not in fields and any(c in r for r in rows):
            fields.append(c)
    for r in rows:
        for c in extra:
            if c in fields:
                r.setdefault(c, '')
    for c in ['market_disagree_flag', 'market_disagree_reason'] + list(GATE_VALUES):
        if c not in fields:
            fields.append(c)
    _write(v2_path, fields, rows)
    return rows


def annotate_day(day, picks_dir=PICKS_DIR):
    d = Path(picks_dir)
    base, v2 = d / f'picks-{day}.csv', d / f'picks-v2-{day}.csv'
    out = {}
    if base.exists():
        rows = annotate_file(base)
        out[base.name] = sum(1 for r in rows if warning(r)[0])
    if v2.exists():
        rows = annotate_v2(base, v2)
        out[v2.name] = sum(1 for r in rows if warning(r)[0])
    return out


def _text(s):
    return html.unescape(re.sub(r'<[^>]+>', '', s or '')).strip()


def _league(v):
    v = _s(v).strip().upper()
    return {'SOCCER': 'EPL', 'NCAAB': 'CBB', 'NCAAF': 'CFB'}.get(v, v)


def inject_daily(doc, daily=None):
    """Add warnings at serve time, including to boards stored before this rule existed."""
    if 'data-market-disagree-injected' in doc:
        return doc
    daily = Path(daily) if daily else ROOT / 'reports' / 'daily'
    m = re.search(r'Slate date:\s*(\d{4}-\d{2}-\d{2})', doc) or re.search(r'data-slate="(\d{4}-\d{2}-\d{2})"', doc)
    picks = daily / 'picks'
    if m:
        path = picks / f'picks-{m.group(1)}.csv'
    else:
        files = sorted(p for p in picks.glob('picks-*.csv') if re.fullmatch(r'picks-\d{4}-\d{2}-\d{2}\.csv', p.name))
        if not files:
            return doc
        path = files[-1]
    if not path.is_file():
        return doc
    _, rows = _read(path)
    flags = {}
    for r in rows:
        flag, reason = warning(r)
        if flag:
            mu = f'{_s(r.get("away"))} @ {_s(r.get("home"))}'
            flags[(_league(r.get('sport')), mu)] = reason
    if not flags:
        return doc
    removed = {'n': 0}

    def row_sub(mo):
        row = mo.group(0)
        if 'class="market-disagree"' in row:
            return row
        open_end = row.find('>')
        tag = row[:open_end]
        lg = re.search(r'data-league="([^"]*)"', tag)
        cells = list(re.finditer(r'<td([^>]*)>(.*?)</td>', row, re.S))
        if not lg or len(cells) < 3:
            return row
        mu = _text(re.split(r'<span class="badge unlined"', cells[1].group(2))[0])
        reason = flags.get((_league(lg.group(1)), mu))
        if reason is None:
            return row
        edits = []
        pick = cells[2]
        pick_inner = re.sub(
            r'<span class="edge3-badge[^"]*"[^>]*>.*?</span>',
            '<span class="edge3-badge" title="market_disagree">no edge (market disagrees)</span>',
            pick.group(2), flags=re.S)
        edits.append((pick.start(2), pick.end(2), pick_inner + warning_html(reason)))
        if len(cells) >= 8:
            edits.append((cells[3].start(2), cells[3].end(2), '<span class="badge low">Caution / Skip</span>'))
            edits.append((cells[7].start(2), cells[7].end(2), '—'))
        if 'data-edge3="1"' in tag:
            removed['n'] += 1
        newtag = tag.replace('data-edge3="1"', 'data-edge3="0"').replace('data-top="1"', 'data-top="0"')
        edits.append((0, open_end, newtag))
        for a, b, val in sorted(edits, reverse=True):
            row = row[:a] + val + row[b:]
        return row

    doc = re.sub(r'<tr\b[^>]*\bdata-league="[^"]*"[^>]*>.*?</tr>', row_sub, doc, flags=re.S)

    def card_sub(mo):
        card = mo.group(0)
        if 'class="market-disagree"' in card:
            return card
        lg = re.search(r'<div class="row-between"><strong>(.*?)</strong>', card, re.S)
        mm = re.search(r'<div class="matchup">(.*?)</div>', card, re.S)
        if not lg or not mm:
            return card
        reason = flags.get((_league(lg.group(1)), _text(mm.group(1))))
        if reason is None:
            return card
        card = card.replace('data-edge3="1"', 'data-edge3="0"')
        card = re.sub(r'<span class="edge3-badge[^"]*"[^>]*>.*?</span>',
                      '<span class="edge3-badge" title="market_disagree">no edge (market disagrees)</span>',
                      card, flags=re.S)
        card = re.sub(r'Suggested stake: \$[0-9.,]+', 'Research / pass', card)
        pm = re.search(r'(<div class="pick-call">.*?</div>)', card, re.S)
        if pm:
            card = card[:pm.end()] + warning_html(reason) + card[pm.end():]
        return card

    doc = re.sub(
        r'<div class="top-card"[^>]*><div class="row-between">.*?<div class="pick-call">.*?</div>'
        r'(?:(?!<div class="top-card"|<h2).)*?<div class="muted">.*?</div>',
        card_sub, doc, flags=re.S)
    if removed['n']:
        def count_sub(mo):
            n = max(0, int(mo.group(2)) - removed['n'])
            return mo.group(1) + str(n) + mo.group(3)
        doc = re.sub(r'(<span class="edge3-note" id="qiso-edge3-count">)(\d+)( of )', count_sub, doc, count=1)
    return doc.replace('<body', '<body data-market-disagree-injected="1"', 1)


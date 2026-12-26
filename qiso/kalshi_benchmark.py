"""NB-50: Kalshi Benchmark archive tab (/kalshi-benchmark) + /api/kalshi-benchmark.

Read-only archive of the Kalshi Prediction Tracker handoff (data/kalshi_benchmark_archive.json).
Every number shown is read from that file. Strictly separate from QISO's main /record W-L totals
and from the live tuning_v2 weights: this module never imports qiso.record or touches tuning_v2.
"""
from __future__ import annotations

import html
import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE_REL = 'data/kalshi_benchmark_archive.json'
ARCHIVE_PATH = ROOT / ARCHIVE_REL
INITIAL_ROWS = 30

SEPARATION_BANNER = ('Kalshi Benchmark Archive — Separate from QISO /record W-L Totals '
                     '& Live tuning_v2 Weights')

_CACHE: Dict[str, Any] = {'mtime': None, 'doc': None}


def load_archive() -> Dict[str, Any]:
    try:
        mtime = ARCHIVE_PATH.stat().st_mtime
    except OSError:
        return {}
    if _CACHE['doc'] is None or _CACHE['mtime'] != mtime:
        try:
            _CACHE['doc'] = json.loads(ARCHIVE_PATH.read_text(encoding='utf-8'))
            _CACHE['mtime'] = mtime
        except (OSError, ValueError):
            return {}
    return _CACHE['doc'] or {}


def _clean(v: Any) -> Any:
    """Replace NaN/inf (invalid JSON) with None, recursively."""
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_clean(x) for x in v]
    return v


def _e(v: Any) -> str:
    return html.escape('' if v is None else str(v))


def _is_nan(v: Any) -> bool:
    return isinstance(v, float) and math.isnan(v)


def _num(v: Any, digits: int = 4) -> str:
    if v is None or v == '' or _is_nan(v):
        return '—'
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, int):
        return f'{v:,}'
    if isinstance(v, float):
        return f'{v:.{digits}f}'
    return _e(v)


def _pct(v: Any, digits: int = 1) -> str:
    if v is None or _is_nan(v) or not isinstance(v, (int, float)):
        return '—'
    return f'{v * 100:.{digits}f}%'


def _signed(v: Any, digits: int = 4) -> str:
    if v is None or _is_nan(v) or not isinstance(v, (int, float)):
        return '—'
    return f'{v:+.{digits}f}'


def _wl(rows: List[Dict[str, Any]]) -> Dict[str, int]:
    out = {'win': 0, 'loss': 0, 'push': 0, 'pending': 0}
    for r in rows:
        o = r.get('outcome')
        if o in ('win', 'loss', 'push'):
            out[o] += 1
        else:
            out['pending'] += 1
    return out


def _rec(w: Dict[str, int]) -> str:
    s = f"{w['win']}–{w['loss']}"
    if w['push']:
        s += f"–{w['push']}"
    return s


def prediction_breakdown(doc: Dict[str, Any]) -> Dict[str, Any]:
    preds = doc.get('predictions') or []
    tracked = [p for p in preds if p.get('policy') == 'tracked']
    shadow = [p for p in preds if p.get('policy') == 'shadow']
    unval = [p for p in tracked if 'UNVALIDATED' in str(p.get('status') or '')]
    shrunk = [p for p in tracked if str(p.get('status') or '') == 'V2_SHRUNK']
    by_league: Dict[str, int] = {}
    for p in preds:
        by_league[str(p.get('league'))] = by_league.get(str(p.get('league')), 0) + 1
    return {
        'tracked': len(tracked), 'shadow': len(shadow),
        'tracked_unvalidated': len(unval), 'tracked_v2_shrunk': len(shrunk),
        'tracked_record': _wl(tracked), 'shadow_record': _wl(shadow),
        'tracked_unvalidated_record': _wl(unval), 'tracked_v2_shrunk_record': _wl(shrunk),
        'by_league': by_league,
    }


def shadow_store_breakdown(doc: Dict[str, Any]) -> Dict[str, Any]:
    rows = doc.get('shadow_price_store') or []
    st: Dict[str, int] = {}
    for r in rows:
        st[str(r.get('status'))] = st.get(str(r.get('status')), 0) + 1
    return {'rows': len(rows), 'record': _wl(rows), 'status': st}


def _archive_rows(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for p in doc.get('predictions') or []:
        status = str(p.get('status') or '')
        rows.append({
            'src': 'prediction', 'id': p.get('pred_id'), 'date': p.get('date'),
            'ts': p.get('ts_utc') or '', 'league': p.get('league'), 'mtype': p.get('mtype'),
            'away': p.get('away'), 'home': p.get('home'), 'pick': p.get('pick'), 'line': p.get('line'),
            'label': 'Tracked' if p.get('policy') == 'tracked' else 'Shadow',
            'validity': 'Unvalidated' if 'UNVALIDATED' in status else ('Baseline' if p.get('policy') == 'shadow' else ''),
            'status': status or (p.get('note') or ''),
            'p_model': p.get('p_v2', p.get('p_model')),
            'p_market': p.get('p_market', p.get('kalshi_pick_mid', p.get('book_p_pick_novig'))),
            'outcome': p.get('outcome'), 'score': p.get('final_score'),
        })
    for s in doc.get('shadow_price_store') or []:
        rows.append({
            'src': 'shadow_price', 'id': s.get('pred_id'), 'date': s.get('logged_date'),
            'ts': s.get('log_ts_utc') or '', 'league': s.get('league'), 'mtype': s.get('mtype'),
            'away': s.get('away'), 'home': s.get('home'), 'pick': s.get('pick'), 'line': s.get('line'),
            'label': 'Shadow', 'validity': '',
            'status': s.get('status'),
            'p_model': None, 'p_market': s.get('kalshi_pick_mid'),
            'outcome': s.get('outcome'), 'score': None,
        })
    rows.sort(key=lambda r: (str(r.get('date') or ''), str(r.get('ts') or '')), reverse=True)
    return rows


def summary(doc: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    doc = load_archive() if doc is None else doc
    counts = dict(doc.get('counts') or {})
    kb = ((doc.get('algorithm_backtest') or {}).get('kalshi') or {})
    return {
        'archive_file': ARCHIVE_REL,
        'generated_utc': doc.get('generated_utc'),
        'source': doc.get('source'),
        'date_range': doc.get('date_range'),
        'counts': counts,
        'walk_forward_backtest_games': kb.get('n_test'),
        'predictions_breakdown': prediction_breakdown(doc),
        'shadow_price_breakdown': shadow_store_breakdown(doc),
        'separate_from_record': True,
        'separate_from_tuning_v2': True,
        'separation_banner': SEPARATION_BANNER,
    }


def api_payload() -> Dict[str, Any]:
    doc = load_archive()
    return _clean({
        'summary': summary(doc),
        'sections': {
            'paper_parlays': doc.get('paper_parlays') or [],
            'combos_settled': doc.get('combos_settled') or [],
            'combo_analysis': doc.get('combo_analysis') or {},
            'probability_change_equations': doc.get('probability_change_equations') or {},
            'algorithm_backtest': doc.get('algorithm_backtest') or {},
            'archive_rows': _archive_rows(doc),
        },
        'labels': {'policy': ['Tracked', 'Shadow'], 'validation': ['Baseline', 'Unvalidated']},
    })


# ------------------------------------------------------------------ nav
_NAV_LINKS_RE = re.compile(r'(<div class="nav-links">)(.*?)(</div>)', re.S)
_HI_LINK_END_RE = re.compile(r'<a class="nav-link[^"]*" href="/intuition">.*?</a>', re.S)
_INJ_LINK_END_RE = re.compile(r'<a class="nav-link[^"]*" href="/injuries">.*?</a>', re.S)

KALSHI_BENCH_NAV_CSS = '''<style id="rcr-nb50-nav-css">
.topbar .nav-link.kalshi-bench-tab,.nav-links .nav-link.kalshi-bench-tab{border:1px solid rgba(45,212,191,.8) !important;color:#5eead4 !important;
background:linear-gradient(180deg,rgba(45,212,191,.16),rgba(3,18,18,.92)) !important;text-shadow:0 0 7px rgba(45,212,191,.7) !important;
box-shadow:0 0 9px rgba(45,212,191,.35) !important}
.topbar .nav-link.kalshi-bench-tab:hover,.topbar .nav-link.kalshi-bench-tab.active,
.nav-links .nav-link.kalshi-bench-tab:hover,.nav-links .nav-link.kalshi-bench-tab.active{
background:linear-gradient(180deg,#99f6e4,#2dd4bf 60%,#0f766e) !important;color:#021414 !important;text-shadow:none !important}
</style>'''


def apply_kalshi_benchmark_nav(doc: str, active: bool = False) -> str:
    """NB-50: add the teal KALSHI BENCHMARK tab right after HUMAN INTUITION in the shared top nav. Idempotent."""
    if '<div class="nav-links">' not in doc:
        return doc

    def fix(m):
        inner = m.group(2)
        if 'href="/kalshi-benchmark"' in inner:
            if active and 'kalshi-bench-tab active' not in inner:
                inner = inner.replace('class="nav-link kalshi-bench-tab" href="/kalshi-benchmark"',
                                      'class="nav-link kalshi-bench-tab active" href="/kalshi-benchmark"', 1)
                return m.group(1) + inner + m.group(3)
            return m.group(0)
        link = '<a class="nav-link kalshi-bench-tab%s" href="/kalshi-benchmark">KALSHI BENCHMARK</a>' % (' active' if active else '')
        anchor = _HI_LINK_END_RE.search(inner) or _INJ_LINK_END_RE.search(inner)
        pos = anchor.end() if anchor else len(inner.rstrip())
        return m.group(1) + inner[:pos] + link + inner[pos:] + m.group(3)

    doc = _NAV_LINKS_RE.sub(fix, doc, count=1)
    if 'id="rcr-nb50-nav-css"' not in doc and 'href="/kalshi-benchmark"' in doc:
        doc = doc.replace('</head>', KALSHI_BENCH_NAV_CSS + '</head>', 1) if '</head>' in doc else KALSHI_BENCH_NAV_CSS + doc
    return doc


# ------------------------------------------------------------------ page
PAGE_CSS = '''<style id="rcr-nb50-kb-css">
.kb-hero{border:1px solid rgba(45,212,191,.5);border-left:3px solid #2dd4bf;padding:16px 18px;margin:8px 0 14px;
background:linear-gradient(135deg,rgba(4,14,16,.92),rgba(6,24,24,.78))}
.kb-hero h1{margin:0 0 6px;font-family:'Orbitron',system-ui,sans-serif;letter-spacing:.14em;font-size:1.35rem;color:#5eead4}
.kb-hero p{margin:6px 0;color:#d6e2ee}
.kb-kicker{font-size:.66rem;letter-spacing:.22em;text-transform:uppercase;color:#9fe9ff}
.kb-sep{border:1px solid rgba(255,214,110,.6);background:rgba(255,214,110,.08);color:#ffe2a3;padding:10px 14px;margin:0 0 16px;
font-weight:700;letter-spacing:.04em}
.kb-card{border:1px solid rgba(45,212,191,.28);background:linear-gradient(135deg,rgba(6,10,16,.85),rgba(10,20,24,.72));padding:14px 16px;margin:0 0 16px}
.kb-card h2{margin:0 0 10px;font-family:'Orbitron',system-ui,sans-serif;font-size:.82rem;letter-spacing:.18em;text-transform:uppercase;color:#5eead4}
.kb-card h3{margin:12px 0 6px;font-size:.9rem;color:#9fe9ff;letter-spacing:.06em}
.kb-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.kb-stat{padding:10px 12px;border:1px solid rgba(45,212,191,.3);background:rgba(4,12,18,.65)}
.kb-stat b{display:block;font-size:1.5rem;color:#fff}.kb-stat span{font-size:.68rem;letter-spacing:.12em;text-transform:uppercase;color:#9fb3c8}
.kb-muted{color:#9fb3c8;font-size:.86rem}
.kb-badge{display:inline-block;padding:1px 7px;border-radius:10px;font-size:.68rem;font-weight:700;letter-spacing:.08em;text-transform:uppercase;margin:1px 3px 1px 0;white-space:nowrap}
.kb-badge.tracked{border:1px solid #38bdf8;color:#bae6fd;background:rgba(56,189,248,.14)}
.kb-badge.shadow{border:1px solid #a78bfa;color:#ddd6fe;background:rgba(167,139,250,.14)}
.kb-badge.baseline{border:1px solid #94a3b8;color:#e2e8f0;background:rgba(148,163,184,.14)}
.kb-badge.unvalidated{border:1px solid #fb923c;color:#fed7aa;background:rgba(251,146,60,.14)}
.kb-badge.paper{border:1px solid #f0b849;color:#ffd98a;background:rgba(240,184,73,.12)}
.kb-badge.won,.kb-badge.win{border:1px solid #00ff88;color:#8bffc6}.kb-badge.lost,.kb-badge.loss{border:1px solid #ff3355;color:#ff8a9a}
.kb-badge.open{border:1px solid #facc15;color:#fef08a}
.kb-scroll{overflow-x:auto;-webkit-overflow-scrolling:touch;max-width:100%}
.kb-table{width:100%;border-collapse:collapse;font-size:.84rem}
.kb-table th,.kb-table td{padding:6px 8px;border-bottom:1px solid rgba(45,212,191,.16);text-align:left;vertical-align:top}
.kb-table th{color:#9fe9ff;font-size:.7rem;letter-spacing:.1em;text-transform:uppercase;white-space:nowrap}
.kb-legs{margin:4px 0 0 16px;padding:0;font-size:.8rem;color:#cbd5e1}
.kb-filters{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 10px}
.kb-filters select,.kb-filters input{background:#07101c;color:#f8fafc;border:1px solid #263854;border-radius:6px;padding:6px 8px;font:inherit;font-size:.88rem;max-width:100%}
.kb-btn{cursor:pointer;border:1px solid #2dd4bf;background:rgba(45,212,191,.14);color:#5eead4;padding:6px 12px;border-radius:6px;font-weight:700;letter-spacing:.06em}
.kb-eq{font-family:ui-monospace,Menlo,monospace;background:#050b14;border:1px solid #1e2f48;padding:8px 10px;display:block;margin:4px 0;overflow-x:auto;color:#e0f2fe}
code{word-break:break-all}
@media (max-width:480px){.kb-hero h1{font-size:1.05rem}.kb-card{padding:10px}.kb-table{font-size:.78rem}.kb-stat b{font-size:1.25rem}}
</style>'''


def _badge(text: str, cls: Optional[str] = None) -> str:
    if not text:
        return ''
    return f'<span class="kb-badge {cls or text.lower()}">{_e(text)}</span>'


def _outcome_badge(o: Any) -> str:
    if o in (None, ''):
        return '<span class="kb-muted">pending</span>'
    return _badge(str(o), str(o).lower())


def _kpis(doc: Dict[str, Any]) -> str:
    s = summary(doc)
    c = s['counts']
    dr = s['date_range'] or ['', '']
    cards = [
        (c.get('predictions'), 'Predictions'),
        (c.get('shadow_price_store'), 'Shadow prices'),
        (c.get('paper_parlays'), 'Paper parlays'),
        (c.get('combos_settled'), 'Finalized combos'),
        (s.get('walk_forward_backtest_games'), 'Walk-forward backtest games'),
    ]
    body = ''.join(f'<div class="kb-stat"><b>{_num(v)}</b><span>{_e(k)}</span></div>' for v, k in cards)
    pb = s['predictions_breakdown']
    sb = s['shadow_price_breakdown']
    return f'''<section class="kb-card" id="kb-kpis"><h2>Archive Summary {_badge('Tracked')}{_badge('Shadow')}</h2>
<div class="kb-kpis">{body}</div>
<p class="kb-muted">Date range <b>{_e(dr[0])}</b> → <b>{_e(dr[1])}</b> · generated {_e(s['generated_utc'])} · source <code>{_e(ARCHIVE_REL)}</code></p>
<div class="kb-scroll"><table class="kb-table"><thead><tr><th>Group</th><th>Label</th><th>Rows</th><th>Graded W–L</th><th>Pending</th></tr></thead><tbody>
<tr><td>Predictions · policy tracked</td><td>{_badge('Tracked')}</td><td>{pb['tracked']}</td><td>{_rec(pb['tracked_record'])}</td><td>{pb['tracked_record']['pending']}</td></tr>
<tr><td>↳ status UNVALIDATED (v1 passthrough)</td><td>{_badge('Tracked')}{_badge('Unvalidated')}</td><td>{pb['tracked_unvalidated']}</td><td>{_rec(pb['tracked_unvalidated_record'])}</td><td>{pb['tracked_unvalidated_record']['pending']}</td></tr>
<tr><td>↳ status V2_SHRUNK</td><td>{_badge('Tracked')}</td><td>{pb['tracked_v2_shrunk']}</td><td>{_rec(pb['tracked_v2_shrunk_record'])}</td><td>{pb['tracked_v2_shrunk_record']['pending']}</td></tr>
<tr><td>Predictions · policy shadow (ATS / totals leans)</td><td>{_badge('Shadow')}</td><td>{pb['shadow']}</td><td>{_rec(pb['shadow_record'])}</td><td>{pb['shadow_record']['pending']}</td></tr>
<tr><td>Shadow price store (Kalshi prices for shadow leans)</td><td>{_badge('Shadow')}</td><td>{sb['rows']}</td><td>{_rec(sb['record'])}</td><td>{sb['record']['pending']}</td></tr>
</tbody></table></div>
<p class="kb-muted">These graded records belong to the Kalshi tracker archive only and are <b>not</b> added to QISO's /record totals.</p></section>'''


def _paper_parlays(doc: Dict[str, Any]) -> str:
    out = []
    for p in doc.get('paper_parlays') or []:
        legs = ''.join(
            f"<li>#{_e(l.get('leg'))} {_e(str(l.get('league') or '').upper())} {_e(l.get('away'))} @ {_e(l.get('home'))} — "
            f"<b>{_e(l.get('pick'))}</b>{(' ' + _e(l.get('line'))) if l.get('line') not in (None, '') else ''} "
            f"({_e(l.get('market'))}) · price {_num(l.get('p_price'), 3)} · {_outcome_badge(l.get('outcome'))}"
            f"{(' · ' + _e(l.get('final_score'))) if l.get('final_score') else ''}</li>"
            for l in (p.get('legs') or []))
        status = p.get('status') or 'open'
        payout = p.get('payout_usd')
        out.append(f'''<tr id="kb-{_e(p.get('parlay_id'))}"><td><code>{_e(p.get('parlay_id'))}</code><br>{_badge('Shadow')}{_badge('Paper', 'paper')}</td>
<td>{_e(p.get('date'))}<br><span class="kb-muted">{_e(p.get('style'))}</span></td>
<td>{_e(p.get('title'))}<ul class="kb-legs">{legs}</ul></td>
<td>{_e(p.get('n_legs'))}</td><td>{_num(p.get('p_ask_product'), 4)}</td><td>${_num(p.get('stake_usd'), 2)}</td>
<td>{_badge(str(status), str(status).lower())}</td><td>{('$' + _num(payout, 2)) if payout is not None else '—'}</td></tr>''')
    return f'''<section class="kb-card" id="kb-parlays"><h2>Paper Parlays {_badge('Shadow')}{_badge('Paper', 'paper')}</h2>
<p class="kb-muted">Paper only — no trades were placed. Not part of QISO /record.</p>
<div class="kb-scroll"><table class="kb-table"><thead><tr><th>Parlay</th><th>Date / style</th><th>Title &amp; legs</th><th>Legs</th><th>Ask product</th><th>Stake</th><th>Status</th><th>Payout</th></tr></thead>
<tbody>{''.join(out)}</tbody></table></div></section>'''


def _combos(doc: Dict[str, Any]) -> str:
    ca = doc.get('combo_analysis') or {}
    per = ca.get('per_position') or {}
    rows = []
    for c in doc.get('combos_settled') or []:
        pp = per.get(c.get('position_id')) or {}
        rows.append(f'''<tr><td><code>{_e(c.get('position_id'))}</code><br>{_badge('Tracked')}</td><td>{_e(c.get('n_legs'))}</td>
<td>${_e(c.get('cost_usd'))}</td><td>${_e(c.get('max_payout_usd'))}</td><td>{_e(c.get('entry_implied_prob'))}</td>
<td>{_num(pp.get('independent_product_at_entry'), 5)}</td><td>{_num(pp.get('product_over_price'), 3)}</td>
<td>{_e(c.get('combo_status'))} · result YES = {_e(c.get('combo_result_yes'))}</td><td>{_e(c.get('n_won'))}–{_e(c.get('n_lost'))}</td><td>${_e(c.get('payout_usd'))}</td>
<td class="kb-muted">Leg {_e(c.get('first_lost_leg'))}: {_e(c.get('first_lost_text'))}</td></tr>''')
    decay = ca.get('leg_count_decay') or {}
    leg_counts: List[str] = []
    for v in decay.values():
        for k in v:
            if k not in leg_counts:
                leg_counts.append(k)
    dhead = ''.join(f'<th>{_e(k)} legs</th>' for k in leg_counts)
    drows = ''.join(f"<tr><td>{_e(pk)}</td>" + ''.join(f'<td>{_num(v.get(k), 4)}</td>' for k in leg_counts) + '</tr>'
                    for pk, v in decay.items())
    mx = ca.get('max_legs_for_target_prob') or {}
    targets: List[str] = []
    for v in mx.values():
        for k in v:
            if k not in targets:
                targets.append(k)
    mrows = ''.join(f"<tr><td>{_e(pk)}</td>" + ''.join(f'<td>{_e(v.get(k, "—"))}</td>' for k in targets) + '</tr>'
                    for pk, v in mx.items())
    tally = ca.get('settled_leg_tally_unique_markets') or {}
    trows = ''.join(f"<tr><td>{_e(k)}</td><td>{_e(v.get('n'))}</td><td>{_e(v.get('won'))}</td><td>{_e(v.get('lost'))}</td></tr>"
                    for k, v in tally.items())
    return f'''<section class="kb-card" id="kb-combos"><h2>Finalized Combos / Combo Analysis {_badge('Tracked')}</h2>
<div class="kb-scroll"><table class="kb-table"><thead><tr><th>Position</th><th>Legs</th><th>Cost</th><th>Max payout</th><th>Entry implied</th><th>Indep. product</th><th>Product / price</th><th>Status</th><th>Legs W–L</th><th>Payout</th><th>First lost leg</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>
<h3>Leg-count decay (combo probability if every leg has the same probability)</h3>
<div class="kb-scroll"><table class="kb-table"><thead><tr><th>Leg prob</th>{dhead}</tr></thead><tbody>{drows}</tbody></table></div>
<h3>Max legs for a target combo probability</h3>
<div class="kb-scroll"><table class="kb-table"><thead><tr><th>Leg prob</th>{''.join(f'<th>{_e(t.replace("_", " "))}</th>' for t in targets)}</tr></thead><tbody>{mrows}</tbody></table></div>
<h3>Settled leg tally (unique markets)</h3>
<div class="kb-scroll"><table class="kb-table"><thead><tr><th>League | market | side</th><th>N</th><th>Won</th><th>Lost</th></tr></thead><tbody>{trows}</tbody></table></div>
<p class="kb-muted">Combo analysis generated {_e(ca.get('generated_utc'))}.</p></section>'''


def _equations(doc: Dict[str, Any]) -> str:
    eq = doc.get('probability_change_equations') or {}
    lw = eq.get('live_weights') or {}
    odb = eq.get('observed_delta_brier') or {}
    cg = eq.get('combo_guardrail') or {}
    wrows = ''.join(
        f"<tr><td>{_e(k)}</td><td>{_num(v, 2)}</td><td>{_badge('Unvalidated') if 'unvalidated' in k else _badge('Tracked')}</td></tr>"
        for k, v in lw.items())
    brows = ''.join(f"<tr><td>{_e(k)}</td><td>{_signed(v)}</td></tr>" for k, v in odb.items())
    crows = ''.join(f"<tr><td>{_e(k)}</td><td>{_e(v)}</td></tr>" for k, v in cg.items())
    return f'''<section class="kb-card" id="kb-equations"><h2>Calibration &amp; Probability-Change Equations {_badge('Baseline')}{_badge('Unvalidated')}</h2>
<h3>Logit update</h3><code class="kb-eq">{_e(eq.get('logit_update'))}</code>
<h3>Brier gate</h3><code class="kb-eq">{_e(eq.get('brier_gate'))}</code>
<h3>Weights recorded in the archive (display only — live tuning_v2 is not read or changed here)</h3>
<div class="kb-scroll"><table class="kb-table"><thead><tr><th>Sport</th><th>Weight</th><th>Label</th></tr></thead><tbody>{wrows}</tbody></table></div>
<h3>Observed Δ Brier (model minus market; positive = worse than market)</h3>
<div class="kb-scroll"><table class="kb-table"><thead><tr><th>Sample</th><th>Δ Brier</th></tr></thead><tbody>{brows}</tbody></table></div>
<h3>Combo guardrail</h3>
<div class="kb-scroll"><table class="kb-table"><thead><tr><th>Rule</th><th>Value</th></tr></thead><tbody>{crows}</tbody></table></div></section>'''


def _algo_table(algos: Dict[str, Any], baseline_names=('market_kalshi', 'market_book')) -> str:
    rows = []
    for name, m in (algos or {}).items():
        if not isinstance(m, dict):
            continue
        bvb = m.get('brier_vs_base') or {}
        ci = bvb.get('ci95') or [None, None]
        roi = m.get('paper_roi') or {}
        label = _badge('Baseline') if name in baseline_names else _badge('Unvalidated')
        rows.append(f"<tr><td>{_e(name)} {label}</td><td>{_num(m.get('n'))}</td><td>{_num(m.get('brier'))}</td>"
                    f"<td>{_num(m.get('logloss'))}</td><td>{_num(m.get('ece'))}</td><td>{_pct(m.get('accuracy'))}</td>"
                    f"<td>{_signed(bvb.get('diff'))}</td><td>[{_signed(ci[0])}, {_signed(ci[1])}]</td>"
                    f"<td>{_e(roi.get('bets', '—'))}</td><td>{_pct(roi.get('roi_after_fees'))}</td></tr>")
    return ('<div class="kb-scroll"><table class="kb-table"><thead><tr><th>Algorithm</th><th>N</th><th>Brier</th><th>Log loss</th>'
            '<th>ECE</th><th>Accuracy</th><th>Brier vs baseline</th><th>95% CI</th><th>Paper bets</th><th>Paper ROI after fees</th></tr></thead>'
            f"<tbody>{''.join(rows)}</tbody></table></div>")


def _backtest(doc: Dict[str, Any]) -> str:
    ab = doc.get('algorithm_backtest') or {}
    k = ab.get('kalshi') or {}
    tw = k.get('test_window_utc') or ['', '']
    parts = [f'''<section class="kb-card" id="kb-backtest"><h2>Walk-Forward Backtest {_badge('Baseline')}{_badge('Unvalidated')}</h2>
<p>{_badge('Paper', 'paper')} Paper only: <b>{_e(ab.get('paper_only'))}</b> · generated {_e(ab.get('generated_pt'))}.
The market price is the {_badge('Baseline')} reference; every model algorithm is {_badge('Unvalidated')} research.</p>
<p class="kb-muted">{_e(ab.get('price_caveat'))}</p>
<h3>Kalshi ({_e(k.get('dataset'))}) — {_num(k.get('n_test'))} test games · window {_e(tw[0])} → {_e(tw[1])}</h3>
{_algo_table(k.get('algorithms') or {})}
<p class="kb-muted">Hedge final weights: {_e(', '.join(f'{a} {w}' for a, w in (k.get('hedge_final_weights') or {}).items()))}</p>''']
    for sub, v in (k.get('subsets') or {}).items():
        if not isinstance(v, dict):
            continue
        inner = {a: m for a, m in v.items() if isinstance(m, dict) and 'brier' in m}
        n = v.get('n')
        parts.append(f'<h3>Kalshi subset: {_e(sub)}{(" — n=" + _num(n)) if n is not None else ""}</h3>{_algo_table(inner)}')
    flb = k.get('flb_buckets') or []
    if flb:
        frows = ''.join(f"<tr><td>{_e(b.get('bucket'))}</td><td>{_e(b.get('n'))}</td><td>{_pct(b.get('priced'))}</td><td>{_pct(b.get('won'))}</td>"
                        f"<td>[{_pct((b.get('wilson95') or [None, None])[0])}, {_pct((b.get('wilson95') or [None, None])[1])}]</td></tr>" for b in flb)
        parts.append('<h3>Favourite-longshot buckets (Kalshi)</h3><div class="kb-scroll"><table class="kb-table"><thead><tr><th>Bucket</th><th>N</th>'
                     f'<th>Priced</th><th>Won</th><th>Wilson 95%</th></tr></thead><tbody>{frows}</tbody></table></div>')
    ref = k.get('reference_strategies') or {}
    if ref:
        rrows = ''.join(f"<tr><td>{_e(n)}</td><td>{_e(v.get('bets'))}</td><td>{_pct(v.get('roi_before_fees'))}</td><td>{_pct(v.get('roi_after_fees'))}</td></tr>"
                        for n, v in ref.items())
        parts.append('<h3>Reference strategies</h3><div class="kb-scroll"><table class="kb-table"><thead><tr><th>Strategy</th><th>Bets</th>'
                     f'<th>ROI before fees</th><th>ROI after fees</th></tr></thead><tbody>{rrows}</tbody></table></div>')
    for key in ('long_nfl', 'long_cfb'):
        v = ab.get(key) or {}
        if not v:
            continue
        w = v.get('test_window') or ['', '']
        ho = v.get('holdout') or {}
        parts.append(f"<h3>{_e(key)} ({_e(v.get('dataset'))}) — {_num(v.get('n_test'))} games · {_e(w[0])} → {_e(w[1])}</h3>"
                     f"<p class='kb-muted'>{_e(v.get('note'))}</p>{_algo_table(v.get('algorithms') or {})}")
        if ho.get('algorithms'):
            parts.append(f"<p class='kb-muted'>Holdout from {_e(ho.get('from'))}, n={_num(ho.get('n'))}</p>{_algo_table(ho.get('algorithms') or {})}")
    t = ab.get('totals_nfl') or {}
    if t:
        cl = t.get('context_logistic') or {}
        cb = t.get('context_logistic_bets') or {}
        w = t.get('test_window') or ['', '']
        bvb = cl.get('brier_vs_base') or {}
        wrows = ''.join(f"<tr><td>{_e(n)} {_badge('Unvalidated')}</td><td>{_e(v.get('bets'))}</td><td>{_e(v.get('hits'))}</td><td>{_pct(v.get('hit_rate'))}</td><td>{_pct(v.get('roi_at_-110'))}</td></tr>"
                        for n, v in (t.get('wind15_rule') or {}).items())
        parts.append(f"<h3>NFL totals ({_e(t.get('dataset'))}) — {_num(t.get('n_test'))} games · {_e(w[0])} → {_e(w[1])}</h3>"
                     f"<p class='kb-muted'>Baseline: {_e(t.get('market_baseline'))}</p>"
                     f"<div class='kb-scroll'><table class='kb-table'><thead><tr><th>Model</th><th>N</th><th>Brier</th><th>Brier vs baseline</th><th>Accuracy</th><th>Bets</th><th>Hit rate</th><th>ROI at -110</th></tr></thead>"
                     f"<tbody><tr><td>context_logistic {_badge('Unvalidated')}</td><td>{_num(cl.get('n'))}</td><td>{_num(cl.get('brier'))}</td><td>{_signed(bvb.get('diff'))}</td>"
                     f"<td>{_pct(cl.get('accuracy'))}</td><td>{_e(cb.get('bets'))}</td><td>{_pct(cb.get('hit_rate'))}</td><td>{_pct(cb.get('roi_at_-110'))}</td></tr></tbody></table></div>"
                     f"<h3>Wind 15+ rule</h3><div class='kb-scroll'><table class='kb-table'><thead><tr><th>Period</th><th>Bets</th><th>Hits</th><th>Hit rate</th><th>ROI at -110</th></tr></thead><tbody>{wrows}</tbody></table></div>")
    hp = ab.get('hyperparameters_fixed_a_priori') or {}
    if hp:
        parts.append('<p class="kb-muted">Hyperparameters fixed a priori: ' + _e(', '.join(f'{a}={b}' for a, b in hp.items())) + '</p>')
    parts.append('</section>')
    return ''.join(parts)


def _row_html(r: Dict[str, Any]) -> str:
    line = '' if r.get('line') in (None, '') else f" {_e(r.get('line'))}"
    src = 'Shadow price' if r.get('src') == 'shadow_price' else 'Prediction'
    return (f"<tr><td>{_e(r.get('date'))}</td><td>{_e(src)}</td><td>{_badge(r.get('label'))}{_badge(r.get('validity'))}</td>"
            f"<td>{_e(str(r.get('league') or '').upper())}</td><td>{_e(r.get('mtype'))}</td>"
            f"<td>{_e(r.get('away'))} @ {_e(r.get('home'))}</td><td><b>{_e(r.get('pick'))}</b>{line}</td>"
            f"<td>{_num(r.get('p_model'), 3)}</td><td>{_num(r.get('p_market'), 3)}</td><td>{_outcome_badge(r.get('outcome'))}</td>"
            f"<td class='kb-muted'>{_e(r.get('score') or '')}</td></tr>")


def _archive_section(doc: Dict[str, Any]) -> str:
    rows = _archive_rows(doc)
    initial = ''.join(_row_html(r) for r in rows[:INITIAL_ROWS])
    leagues = sorted({str(r.get('league')) for r in rows})
    lopts = ''.join(f'<option value="{_e(l)}">{_e(l.upper())}</option>' for l in leagues)
    n_pred = len(doc.get('predictions') or [])
    n_shadow = len(doc.get('shadow_price_store') or [])
    return f'''<section class="kb-card" id="kb-archive"><h2>Predictions &amp; Shadow Price Archive {_badge('Tracked')}{_badge('Shadow')}</h2>
<p class="kb-muted">{n_pred} predictions + {n_shadow} shadow price rows = {len(rows)} archive rows, newest first.
Showing the latest {min(INITIAL_ROWS, len(rows))} on load; use the filters or “Show more” to browse the rest (loaded on demand from <code>/api/kalshi-benchmark</code>).</p>
<div class="kb-filters">
<select id="kb-f-src" aria-label="Source"><option value="">All sources</option><option value="prediction">Predictions</option><option value="shadow_price">Shadow prices</option></select>
<select id="kb-f-label" aria-label="Label"><option value="">Tracked + Shadow</option><option value="Tracked">Tracked</option><option value="Shadow">Shadow</option></select>
<select id="kb-f-league" aria-label="League"><option value="">All leagues</option>{lopts}</select>
<select id="kb-f-out" aria-label="Outcome"><option value="">All outcomes</option><option value="win">Win</option><option value="loss">Loss</option><option value="push">Push</option><option value="pending">Pending</option></select>
<input id="kb-f-q" type="search" placeholder="Search team or pick" aria-label="Search">
<button class="kb-btn" id="kb-more" type="button">Show more</button>
</div>
<p class="kb-muted" id="kb-count"></p>
<div class="kb-scroll" style="max-height:70vh;overflow-y:auto"><table class="kb-table" id="kb-archive-table"><thead><tr><th>Date</th><th>Source</th><th>Labels</th><th>League</th><th>Market</th><th>Matchup</th><th>Pick</th><th>Model p</th><th>Market p</th><th>Outcome</th><th>Score</th></tr></thead>
<tbody>{initial}</tbody></table></div></section>'''


PAGE_JS = '''<script id="rcr-nb50-kb-js">
(function(){
  var rows=null, shown=%d, step=%d;
  var $=function(id){return document.getElementById(id)};
  var tb=document.querySelector('#kb-archive-table tbody');
  if(!tb) return;
  function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]})}
  function badge(t){return t?'<span class="kb-badge '+esc(String(t).toLowerCase())+'">'+esc(t)+'</span>':''}
  function num(v){return (v==null||v==='')?'—':(typeof v==='number'?v.toFixed(3):esc(v))}
  function rowHtml(r){
    var line=(r.line==null||r.line==='')?'':' '+esc(r.line);
    var o=r.outcome?badge(r.outcome):'<span class="kb-muted">pending</span>';
    return '<tr><td>'+esc(r.date)+'</td><td>'+(r.src==='shadow_price'?'Shadow price':'Prediction')+'</td><td>'+badge(r.label)+badge(r.validity)+'</td>'+
      '<td>'+esc(String(r.league||'').toUpperCase())+'</td><td>'+esc(r.mtype)+'</td><td>'+esc(r.away)+' @ '+esc(r.home)+'</td>'+
      '<td><b>'+esc(r.pick)+'</b>'+line+'</td><td>'+num(r.p_model)+'</td><td>'+num(r.p_market)+'</td><td>'+o+'</td><td class="kb-muted">'+esc(r.score||'')+'</td></tr>';
  }
  function current(){
    var src=$('kb-f-src').value, lab=$('kb-f-label').value, lg=$('kb-f-league').value, oc=$('kb-f-out').value, q=$('kb-f-q').value.trim().toLowerCase();
    return rows.filter(function(r){
      if(src&&r.src!==src) return false;
      if(lab&&r.label!==lab) return false;
      if(lg&&String(r.league)!==lg) return false;
      if(oc==='pending'){ if(r.outcome) return false } else if(oc&&r.outcome!==oc) return false;
      if(q&&(String(r.away)+' '+String(r.home)+' '+String(r.pick)).toLowerCase().indexOf(q)<0) return false;
      return true;
    });
  }
  function render(){
    if(!rows) return;
    var list=current();
    tb.innerHTML=list.slice(0,shown).map(rowHtml).join('');
    $('kb-count').textContent='Showing '+Math.min(shown,list.length)+' of '+list.length+' matching rows ('+rows.length+' total).';
    $('kb-more').style.display=shown<list.length?'':'none';
  }
  function ensure(cb){
    if(rows){cb();return}
    fetch('/api/kalshi-benchmark').then(function(r){return r.json()}).then(function(d){
      rows=(d.sections&&d.sections.archive_rows)||[]; cb();
    }).catch(function(){$('kb-count').textContent='Could not load the full archive; showing the latest rows only.'});
  }
  ['kb-f-src','kb-f-label','kb-f-league','kb-f-out'].forEach(function(id){$(id).addEventListener('change',function(){shown=step;ensure(render)})});
  $('kb-f-q').addEventListener('input',function(){shown=step;ensure(render)});
  $('kb-more').addEventListener('click',function(){shown+=step*2;ensure(render)});
})();
</script>''' % (INITIAL_ROWS, INITIAL_ROWS)


def render_kalshi_benchmark_page() -> str:
    from qiso import tools_pages as T
    doc = load_archive()
    if not doc:
        body = f'<section class="kb-sep">{_e(SEPARATION_BANNER)}</section><p>Archive file <code>{ARCHIVE_REL}</code> is unavailable.</p>'
    else:
        dr = doc.get('date_range') or ['', '']
        body = f'''<section class="kb-hero" id="kb-header">
  <div class="kb-kicker">Rock City Read · QISO · Kalshi Prediction Tracker archive</div>
  <h1>KALSHI BENCHMARK</h1>
  <p>Read-only archive of the Kalshi Prediction Tracker's logged predictions, shadow prices, paper parlays, finalized combos,
  calibration equations, and walk-forward backtests from <b>{_e(dr[0])}</b> to <b>{_e(dr[1])}</b>.
  {_badge('Tracked')} = logged tracker predictions &amp; settled combos · {_badge('Shadow')} = shadow leans, shadow prices &amp; paper parlays ·
  {_badge('Baseline')} = market reference · {_badge('Unvalidated')} = research not proven against the market.</p>
</section>
<div class="kb-sep" id="kb-separation">{_e(SEPARATION_BANNER)}</div>
{_kpis(doc)}
{_paper_parlays(doc)}
{_combos(doc)}
{_equations(doc)}
{_backtest(doc)}
{_archive_section(doc)}'''
    page = T._shell('Kalshi Benchmark', '/kalshi-benchmark', body, extra_css=PAGE_CSS, extra_js=PAGE_JS)
    return apply_kalshi_benchmark_nav(page, active=True)

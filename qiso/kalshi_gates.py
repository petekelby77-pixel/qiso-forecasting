"""Kalshi Dec 26 probability-change gates (paper / research display only).

Three pieces, none of which read or change live tuning_v2 weights:

1. Market-to-model log-odds shrinkage
     Delta logit(p) = logit(p_v2) - logit(p_mkt) = w * (logit(p_model) - logit(p_mkt))
     p_v2 = sigmoid(logit(p_mkt) + Delta logit(p))
2. Out-of-sample Brier-vs-market update gate
     Delta Brier(w) = (1/n) * sum[(p_i(w) - y_i)^2 - (p_mkt,i - y_i)^2]
     Raise w only when out-of-sample Delta Brier(w) < 0 AND the 95% CI upper bound is < 0.
     Otherwise the status stays "Baseline" (w near 0 / market baseline).
3. Combo expected-loss guardrail (used by parlay_builder)
     P_k = prod(p_j); Delta E[losses] per added leg = +(1 - p_k); E[losses] = sum(1 - p_j) <= 1.0;
     8-leg soft cap; one leg per game.

Reference numbers come from data/kalshi_gates_snapshot.json (shipped with the repo so the page
works on Render without the Kalshi tracker handoff file), falling back to constants below.
"""
from __future__ import annotations

import html
import json
import math
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_PATH = ROOT / 'data' / 'kalshi_gates_snapshot.json'

PROB_EPS = 1e-6
MAX_EXPECTED_LOSSES = 1.0
MAX_LEGS_SOFT_CAP = 8

STATUS_BASELINE = 'Baseline'
STATUS_VALIDATED = 'Validated Edge'

FALLBACK_SNAPSHOT: Dict[str, Any] = {
    'snapshot': 'kalshi_gates_dec26_fallback',
    'as_of': '2026-12-26',
    'paper_only': True,
    'reference_weights': [
        {'sport': 'NFL', 'w': 0.05, 'mean_abs_dp': 0.0038, 'n_today': 2, 'status': 'reference'},
        {'sport': 'CFB', 'w': 0.10, 'mean_abs_dp': 0.0116, 'n_today': 4, 'status': 'reference'},
        {'sport': 'NBA', 'w': 1.00, 'mean_abs_dp': 0.0740, 'n_today': 8, 'status': 'unvalidated passthrough'},
    ],
    'brier_observations': [
        {'label': 'NFL ML', 'sport': 'NFL', 'delta_brier': 0.0005, 'brier_model': 0.1766,
         'brier_market': 0.1761, 'n': 41, 'ci95': None, 'out_of_sample': True},
        {'label': 'CFB ML', 'sport': 'CFB', 'delta_brier': 0.0010, 'brier_model': 0.2245,
         'brier_market': 0.2235, 'n': 22, 'ci95': None, 'out_of_sample': True},
        {'label': 'Walk-forward football backtest (Oct 7 - Dec 5, 2026)', 'sport': 'NFL+CFB',
         'delta_brier': 0.0001, 'brier_model': 0.1908, 'brier_market': 0.1907, 'n': 1025,
         'ci95': [-0.000369, 0.000560], 'out_of_sample': True},
    ],
    'combo_guardrail': {'max_expected_losses': 1.0, 'max_legs': 8, 'one_leg_per_game': True},
}


# ---------------------------------------------------------------- shrinkage math

def clamp_prob(p: float, eps: float = PROB_EPS) -> float:
    """Clamp a probability into [eps, 1 - eps] so logit/sigmoid stay finite."""
    v = float(p)
    if math.isnan(v):
        raise ValueError('probability is NaN')
    return min(1.0 - eps, max(eps, v))


def logit(p: float) -> float:
    q = clamp_prob(p)
    return math.log(q / (1.0 - q))


def sigmoid(x: float) -> float:
    x = float(x)
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    z = math.exp(x)
    return z / (1.0 + z)


def delta_logit(p_model: float, p_mkt: float, w: float) -> float:
    """Delta logit(p) = w * (logit(p_model) - logit(p_mkt))."""
    return float(w) * (logit(p_model) - logit(p_mkt))


def shrink_probability(p_model: float, p_mkt: float, w: float) -> float:
    """p_v2 = sigmoid(logit(p_mkt) + w * (logit(p_model) - logit(p_mkt)))."""
    return sigmoid(logit(p_mkt) + delta_logit(p_model, p_mkt, w))


def shrinkage_detail(p_model: float, p_mkt: float, w: float) -> Dict[str, float]:
    d = delta_logit(p_model, p_mkt, w)
    p_v2 = sigmoid(logit(p_mkt) + d)
    return {'p_model': float(p_model), 'p_mkt': float(p_mkt), 'w': float(w),
            'delta_logit': d, 'p_v2': p_v2, 'dp': p_v2 - float(p_mkt)}


# ---------------------------------------------------------------- Brier gate

def brier_score(ps: Sequence[float], ys: Sequence[float]) -> float:
    if not ps or len(ps) != len(ys):
        raise ValueError('need equal non-empty probability and outcome lists')
    return sum((float(p) - float(y)) ** 2 for p, y in zip(ps, ys)) / len(ps)


def delta_brier(ps_w: Sequence[float], ps_mkt: Sequence[float], ys: Sequence[float],
                ci95: Optional[Sequence[float]] = None) -> Dict[str, Any]:
    """Delta Brier(w) with an optional paired 95% CI (normal approx. when not supplied)."""
    n = len(ys)
    if n == 0 or len(ps_w) != n or len(ps_mkt) != n:
        raise ValueError('need equal non-empty lists')
    diffs = [(float(a) - float(y)) ** 2 - (float(b) - float(y)) ** 2
             for a, b, y in zip(ps_w, ps_mkt, ys)]
    d = sum(diffs) / n
    if ci95 is None and n > 1:
        var = sum((x - d) ** 2 for x in diffs) / (n - 1)
        se = math.sqrt(var / n)
        ci95 = [d - 1.96 * se, d + 1.96 * se]
    return {'delta_brier': d, 'n': n,
            'brier_model': brier_score(ps_w, ys), 'brier_market': brier_score(ps_mkt, ys),
            'ci95': list(ci95) if ci95 is not None else None}


def gate_decision(delta: Optional[float], ci95: Optional[Sequence[float]] = None,
                  out_of_sample: bool = True) -> Dict[str, Any]:
    """Validated Edge only if out-of-sample Delta Brier < 0 with CI upper bound < 0."""
    reasons: List[str] = []
    if delta is None:
        reasons.append('no Delta Brier available')
    elif not out_of_sample:
        reasons.append('not out-of-sample')
    elif float(delta) >= 0:
        reasons.append('Delta Brier is not below 0 (model no better than market)')
    elif ci95 is None or len(ci95) < 2:
        reasons.append('Delta Brier < 0 but no confidence interval')
    elif float(ci95[1]) >= 0:
        reasons.append('Delta Brier < 0 but CI is not entirely below 0')
    status = STATUS_VALIDATED if not reasons else STATUS_BASELINE
    return {'status': status, 'raise_w': status == STATUS_VALIDATED,
            'reason': 'beats market close out of sample with CI below 0' if not reasons else '; '.join(reasons)}


# ---------------------------------------------------------------- snapshot

def load_snapshot(path: Optional[Path] = None) -> Dict[str, Any]:
    p = Path(path) if path is not None else SNAPSHOT_PATH
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
        if isinstance(data, dict) and data.get('brier_observations') and data.get('reference_weights'):
            data = dict(data)
            data['_loaded_from'] = p.name
            return data
    except Exception:
        pass
    data = json.loads(json.dumps(FALLBACK_SNAPSHOT))
    data['_loaded_from'] = 'fallback constants'
    return data


def gate_summary(snapshot: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    snap = snapshot or load_snapshot()
    obs = []
    for o in snap.get('brier_observations', []):
        dec = gate_decision(o.get('delta_brier'), o.get('ci95'), bool(o.get('out_of_sample', True)))
        obs.append({**o, **dec})
    overall = STATUS_VALIDATED if obs and all(o['status'] == STATUS_VALIDATED for o in obs) else STATUS_BASELINE
    return {'as_of': snap.get('as_of'), 'loaded_from': snap.get('_loaded_from'),
            'reference_weights': snap.get('reference_weights', []),
            'brier_observations': obs, 'overall_status': overall,
            'combo_guardrail': snap.get('combo_guardrail', FALLBACK_SNAPSHOT['combo_guardrail']),
            'paper_only': True}


# ---------------------------------------------------------------- combo guardrail

_PROB_KEYS = ('p', 'prob', 'probability', 'win_prob', 'p_price', 'p_market_novig', 'p_market',
              'p_v2', 'model_prob', 'market_prob')


def _norm_prob(v: Any) -> Optional[float]:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    if math.isnan(x):
        return None
    if 1.0 < x <= 100.0:
        x = x / 100.0
    if not (0.0 < x <= 1.0):
        return None
    return x


def _american_implied(odds: Any) -> Optional[float]:
    try:
        o = float(odds)
    except (TypeError, ValueError):
        return None
    if o == 0 or -100 < o < 100:
        return None
    return 100.0 / (o + 100.0) if o > 0 else (-o) / (-o + 100.0)


def leg_probability(leg: Dict[str, Any]) -> Dict[str, Any]:
    for k in _PROB_KEYS:
        if leg.get(k) is not None:
            p = _norm_prob(leg.get(k))
            if p is not None:
                return {'p': p, 'source': k}
    p = _american_implied(leg.get('odds'))
    if p is not None:
        return {'p': p, 'source': 'implied_from_american_odds'}
    return {'p': None, 'source': None}


def _game_key(leg: Dict[str, Any]) -> str:
    for k in ('event_id', 'game', 'matchup'):
        v = leg.get(k)
        if v is not None and str(v).strip():
            return str(v).strip().lower()
    a, h = leg.get('away'), leg.get('home')
    if a and h:
        return f'{a} @ {h}'.strip().lower()
    return ''


def expected_loss_guardrail(legs: Iterable[Dict[str, Any]],
                            max_expected_losses: float = MAX_EXPECTED_LOSSES,
                            max_legs: int = MAX_LEGS_SOFT_CAP) -> Dict[str, Any]:
    legs = list(legs or [])
    leg_deltas: List[Dict[str, Any]] = []
    running_p = 1.0
    running_el = 0.0
    missing = 0
    for i, leg in enumerate(legs, 1):
        lp = leg_probability(leg if isinstance(leg, dict) else {})
        p = lp['p']
        leg = leg if isinstance(leg, dict) else {}
        label = leg.get('pick') or leg.get('team') or leg.get('game') or f'leg {i}'
        row: Dict[str, Any] = {'leg': i, 'label': str(label), 'game': _game_key(leg),
                               'p': None if p is None else round(p, 4), 'p_source': lp['source']}
        if p is None:
            missing += 1
            row.update({'delta_expected_losses': None, 'cumulative_expected_losses': None,
                        'cumulative_probability': None})
        else:
            running_p *= p
            running_el += (1.0 - p)
            row.update({'delta_expected_losses': round(1.0 - p, 4),
                        'cumulative_expected_losses': round(running_el, 4),
                        'cumulative_probability': round(running_p, 6)})
        leg_deltas.append(row)

    warnings: List[str] = []
    complete = missing == 0 and len(legs) > 0
    expected_losses = round(running_el, 4) if complete else None
    within = None if expected_losses is None else expected_losses <= max_expected_losses + 1e-12
    if missing:
        warnings.append(f'{missing} leg(s) have no usable win probability; expected-loss meter incomplete.')
    if within is False:
        warnings.append(f'Expected losses {expected_losses:.2f} exceed the combo cap of {max_expected_losses:.1f} '
                        f'(sum of 1 - p per leg).')
    over_soft_cap = len(legs) > max_legs
    if over_soft_cap:
        warnings.append(f'{len(legs)} legs exceeds the {max_legs}-leg soft cap.')

    seen: Dict[str, int] = {}
    for r in leg_deltas:
        if r['game']:
            seen[r['game']] = seen.get(r['game'], 0) + 1
    dupes = sorted(g for g, c in seen.items() if c > 1)
    if dupes:
        warnings.append('More than one leg from the same game: ' + ', '.join(dupes) + ' (one leg per game).')

    meter_pct = None if expected_losses is None else round(min(100.0, 100.0 * expected_losses / max_expected_losses), 1)
    return {
        'rule': 'sum(1 - p_j) <= 1.0; max 8 legs; one leg per game',
        'paper_only': True,
        'n_legs': len(legs),
        'expected_losses': expected_losses,
        'max_expected_losses': max_expected_losses,
        'within_expected_loss_cap': within,
        'expected_loss_meter_pct': meter_pct,
        'combined_probability': round(running_p, 6) if complete else None,
        'max_legs_soft_cap': max_legs,
        'over_soft_leg_cap': over_soft_cap,
        'one_leg_per_game': not dupes,
        'duplicate_games': dupes,
        'leg_deltas': leg_deltas,
        'warnings': warnings,
        'passes': bool(within) and not over_soft_cap and not dupes,
    }


# ---------------------------------------------------------------- /record widget

GATE_CSS = """
.kg-card{margin:0 0 18px}
.kg-badge{display:inline-block;padding:3px 10px;border-radius:999px;font-family:'Orbitron',system-ui,sans-serif;font-size:.62rem;letter-spacing:.16em;text-transform:uppercase;border:1px solid #ffb800;color:#ffe08a}
.kg-badge.ok{border-color:#00ff88;color:#7dffbf}
.kg-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
@media (max-width:760px){.kg-grid{grid-template-columns:1fr}}
.kg-eq{font-family:'JetBrains Mono',monospace;font-size:.8rem;color:#cfefff;background:rgba(4,8,14,.7);border:1px solid rgba(0,212,255,.3);padding:8px 10px;margin:6px 0}
"""


def _signed(v: Optional[float], nd: int = 4) -> str:
    if v is None:
        return '—'
    return ('+' if v > 0 else ('−' if v < 0 else '')) + f'{abs(v):.{nd}f}'


def record_widget_html(snapshot: Optional[Dict[str, Any]] = None) -> str:
    s = gate_summary(snapshot)
    e = html.escape
    overall = s['overall_status']
    badge_cls = 'ok' if overall == STATUS_VALIDATED else ''

    wrows = ''.join(
        f"<tr><td>{e(str(w.get('sport')))}</td><td>{float(w.get('w', 0)):.2f}</td>"
        f"<td>{float(w.get('mean_abs_dp', 0)):.4f}</td><td>{int(w.get('n_today', 0))}</td>"
        f"<td>{e(str(w.get('status', '')))}</td></tr>"
        for w in s['reference_weights'])
    brows = ''
    for o in s['brier_observations']:
        ci = o.get('ci95')
        ci_txt = f"{_signed(ci[0])} to {_signed(ci[1])}" if ci else 'not reported'
        ok = ' ok' if o['status'] == STATUS_VALIDATED else ''
        brows += (f"<tr><td>{e(str(o.get('label')))}</td><td>{_signed(o.get('delta_brier'))}</td>"
                  f"<td>{float(o['brier_model']):.4f} vs {float(o['brier_market']):.4f}</td>"
                  f"<td>{int(o.get('n', 0)):,}</td><td>{ci_txt}</td>"
                  f"<td><span class=\"kg-badge{ok}\">{e(o['status'])}</span></td></tr>")
    g = s['combo_guardrail']
    return f'''<section class="tp-panel kg-card" id="kalshi-gates" aria-label="Brier-vs-Market Gate and Log-Odds Shrinkage">
<div style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;align-items:center"><h2 style="margin:0">Brier-vs-Market Gate &amp; Log-Odds Shrinkage</h2>
<span class="kg-badge {badge_cls}" id="kalshi-gate-status">{e(overall)}</span></div>
<p class="rec-note">Kalshi tracker Dec 26 probability-change work, shown for research only. Separate from the headline Win-Loss record above, and it does not change QISO's live model weights.</p>
<div class="kg-grid"><div>
<h3 style="margin:.4rem 0">Log-odds shrinkage</h3>
<div class="kg-eq">&Delta; logit(p) = logit(p_v2) &minus; logit(p_mkt) = w &middot; (logit(p_model) &minus; logit(p_mkt))</div>
<div class="kg-eq">p_v2 = sigmoid(logit(p_mkt) + &Delta; logit(p))</div>
<div class="tp-table-wrap"><table class="tp-table"><thead><tr><th>Sport</th><th>w</th><th>Mean |&Delta;p|</th><th>n today</th><th>Status</th></tr></thead><tbody>{wrows}</tbody></table></div>
<p class="rec-note">w = 0 keeps the market price; w = 1 passes the raw model through. NBA w = 1.00 is an unvalidated passthrough.</p></div>
<div>
<h3 style="margin:.4rem 0">Brier-vs-market update gate</h3>
<div class="kg-eq">&Delta; Brier(w) = (1/n) &middot; &Sigma;[(p_i(w) &minus; y_i)&sup2; &minus; (p_mkt,i &minus; y_i)&sup2;]</div>
<p class="rec-note">Raise w only when out-of-sample &Delta; Brier(w) &lt; 0 with its 95% CI entirely below 0. Positive &Delta; Brier means the model scored worse than the market.</p>
<div class="tp-table-wrap"><table class="tp-table"><thead><tr><th>Sample</th><th>&Delta; Brier</th><th>Model vs market</th><th>n</th><th>95% CI</th><th>Gate</th></tr></thead><tbody>{brows}</tbody></table></div></div></div>
<p class="rec-note">Combo guardrail: expected losses &Sigma;(1 &minus; p_j) &le; {float(g.get('max_expected_losses', 1.0)):.1f}, at most {int(g.get('max_legs', 8))} legs, one leg per game. Exposed on <code>/api/parlay</code> as <code>expected_loss_guardrail</code>. Source snapshot: {e(str(s.get('loaded_from')))} ({e(str(s.get('as_of')))}). Paper / research only &mdash; not betting advice.</p>
</section>'''


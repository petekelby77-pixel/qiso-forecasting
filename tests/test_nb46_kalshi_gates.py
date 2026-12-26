"""Kalshi Dec 26 probability-change gates: shrinkage, Brier-vs-market gate, /record widget,
and the parlay expected-loss guardrail. Paper / research only."""
from __future__ import annotations

import json
import math
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from parlay_builder import build_parlay
from qiso import kalshi_gates as KG
from web_service import Handler

ROOT = Path(__file__).resolve().parents[1]
HANDOFF = Path('/workspace/predictions/kalshi_tracker_handoff_2026-12-26.json')


def _get(path):
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{server.server_port}{path}') as resp:
            return resp.status, resp.read().decode('utf-8')
    finally:
        server.shutdown()
        server.server_close()


def _post(path, payload):
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        req = urllib.request.Request(f'http://127.0.0.1:{server.server_port}{path}',
                                     data=json.dumps(payload).encode(),
                                     headers={'Content-Type': 'application/json'}, method='POST')
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.load(resp)
    finally:
        server.shutdown()
        server.server_close()


# ------------------------------------------------------------ log-odds shrinkage

def test_shrinkage_w_zero_returns_market_and_w_one_returns_model():
    assert KG.shrink_probability(0.62, 0.79, 0.0) == pytest.approx(0.79, abs=1e-12)
    assert KG.shrink_probability(0.62, 0.79, 1.0) == pytest.approx(0.62, abs=1e-12)


def test_delta_logit_matches_equation():
    pm, pk, w = 0.8377, 0.7335, 0.10
    d = KG.delta_logit(pm, pk, w)
    assert d == pytest.approx(w * (KG.logit(pm) - KG.logit(pk)))
    p_v2 = KG.shrink_probability(pm, pk, w)
    assert KG.logit(p_v2) - KG.logit(pk) == pytest.approx(d, abs=1e-12)
    assert KG.sigmoid(KG.logit(pk) + d) == pytest.approx(p_v2, abs=1e-12)


def test_edge_clamping_keeps_logit_finite():
    for p in (0.0, 1.0, -0.2, 1.7):
        assert math.isfinite(KG.logit(p))
    assert KG.clamp_prob(0.0) == KG.PROB_EPS
    assert KG.clamp_prob(1.0) == 1 - KG.PROB_EPS
    v = KG.shrink_probability(1.0, 0.0, 0.5)
    assert 0.0 < v < 1.0 and math.isfinite(v)
    with pytest.raises(ValueError):
        KG.logit(float('nan'))


@pytest.mark.skipif(not HANDOFF.exists(), reason='Kalshi handoff not present')
def test_dec26_reference_weights_reproduce_logged_v2():
    d = json.loads(HANDOFF.read_text())
    w = {'nfl': 0.05, 'cfb': 0.10, 'nba': 1.0}
    checked = 0
    for p in d['predictions']:
        if p.get('date') != '2026-12-26' or p.get('mtype') != 'ml' or p.get('p_market') is None:
            continue
        if not str(p.get('start_pt', '')).startswith('2026-12-26'):
            continue
        got = KG.shrink_probability(p['p_model'], p['p_market'], w[p['league']])
        assert got == pytest.approx(p['p_v2'], abs=2e-3), p['pred_id']
        checked += 1
    assert checked >= 14


def test_snapshot_reference_weights():
    s = KG.load_snapshot()
    assert s['_loaded_from'] == 'kalshi_gates_snapshot.json'
    by = {w['sport']: w for w in s['reference_weights']}
    assert by['NFL']['w'] == 0.05 and by['NFL']['mean_abs_dp'] == 0.0038 and by['NFL']['n_today'] == 2
    assert by['CFB']['w'] == 0.10 and by['CFB']['mean_abs_dp'] == 0.0116 and by['CFB']['n_today'] == 4
    assert by['NBA']['w'] == 1.00 and by['NBA']['mean_abs_dp'] == 0.0740 and by['NBA']['n_today'] == 8
    assert 'unvalidated' in by['NBA']['status']


# ------------------------------------------------------------ Brier gate

def test_delta_brier_formula():
    ys = [1, 0, 1, 1]
    pm = [0.6, 0.4, 0.7, 0.55]
    pk = [0.65, 0.45, 0.6, 0.5]
    r = KG.delta_brier(pm, pk, ys)
    expect = sum((a - y) ** 2 - (b - y) ** 2 for a, b, y in zip(pm, pk, ys)) / 4
    assert r['delta_brier'] == pytest.approx(expect)
    assert r['n'] == 4 and r['ci95'] is not None


def test_gate_baseline_vs_validated_edge():
    assert KG.gate_decision(0.0005, [-0.001, 0.002])['status'] == 'Baseline'
    assert KG.gate_decision(-0.002, [-0.004, 0.0005])['status'] == 'Baseline'   # CI crosses 0
    assert KG.gate_decision(-0.002, None)['status'] == 'Baseline'               # no CI
    assert KG.gate_decision(-0.002, [-0.004, -0.0005], out_of_sample=False)['status'] == 'Baseline'
    v = KG.gate_decision(-0.002, [-0.004, -0.0005])
    assert v['status'] == 'Validated Edge' and v['raise_w'] is True


def test_observed_dec26_values_keep_baseline():
    s = KG.gate_summary()
    obs = {o['label'].split(' (')[0]: o for o in s['brier_observations']}
    assert obs['NFL ML']['delta_brier'] == 0.0005 and obs['NFL ML']['n'] == 41
    assert obs['CFB ML']['delta_brier'] == 0.0010 and obs['CFB ML']['n'] == 22
    wf = [o for o in s['brier_observations'] if o['n'] == 1025][0]
    assert wf['delta_brier'] == 0.0001 and wf['brier_model'] == 0.1908 and wf['brier_market'] == 0.1907
    assert all(o['status'] == 'Baseline' for o in s['brier_observations'])
    assert s['overall_status'] == 'Baseline'


def test_snapshot_missing_uses_fallback_constants(tmp_path):
    s = KG.load_snapshot(tmp_path / 'absent.json')
    assert s['_loaded_from'] == 'fallback constants'
    assert KG.gate_summary(s)['overall_status'] == 'Baseline'
    assert 'Brier-vs-Market Gate' in KG.record_widget_html(s)


# ------------------------------------------------------------ /record widget

def test_record_route_renders_gate_widget_and_keeps_headline():
    from qiso.record import record_stats, _rec, _pct
    st = record_stats()
    code, doc = _get('/record')
    assert code == 200
    assert 'id="kalshi-gates"' in doc
    assert 'Brier-vs-Market Gate &amp; Log-Odds Shrinkage' in doc
    assert 'id="kalshi-gate-status">Baseline<' in doc
    for needle in ('+0.0005', '0.1766 vs 0.1761', '+0.0010', '0.2245 vs 0.2235', '1,025', 'unvalidated passthrough'):
        assert needle in doc, needle
    o = st['overall']
    assert f'<div class="n">{_rec(o)}</div>' in doc
    assert _pct(o['pct']) in doc
    # widget sits after the headline KPIs, not before them
    assert doc.index('Overall Settled Record') < doc.index('id="kalshi-gates"')


def test_record_headline_is_current_ledger_record():
    from qiso.record import record_stats, _rec, _pct
    o = record_stats()['overall']
    # Informational: headline comes from the graded ledger and must be untouched by the widget.
    _, doc = _get('/record')
    assert f"<div class=\"n\">{_rec(o)}</div>" in doc and (o['w'], o['l']) == (1117, 454)
    assert _pct(o['pct']) == '71.1%'


# ------------------------------------------------------------ parlay guardrail

TOP4 = [
    {'pick': 'Cincinnati Bengals', 'league': 'NFL', 'event_id': '401873145', 'p_market_novig': 0.7901, 'odds': -376},
    {'pick': 'Memphis Grizzlies', 'league': 'NBA', 'event_id': '401910194', 'p_market_novig': 0.7512, 'odds': -302},
    {'pick': 'Minnesota Vikings', 'league': 'NFL', 'event_id': '401873147', 'p_market_novig': 0.7451, 'odds': -292},
    {'pick': 'James Madison Dukes', 'league': 'CFB', 'event_id': '401874418', 'p_market_novig': 0.7335, 'odds': -275},
]


def test_paper_top4_example_within_cap():
    res = build_parlay(TOP4, stake=10.0)
    g = res['expected_loss_guardrail']
    assert res['expected_losses'] == pytest.approx(0.9801, abs=1e-4)
    assert res['within_expected_loss_cap'] is True
    assert res['max_legs_soft_cap'] == 8
    assert g['combined_probability'] == pytest.approx(0.3244, abs=1e-4)
    assert g['one_leg_per_game'] is True and g['passes'] is True
    assert res['guardrail_warnings'] == []
    deltas = [r['delta_expected_losses'] for r in res['leg_deltas']]
    assert deltas == pytest.approx([0.2099, 0.2488, 0.2549, 0.2665], abs=1e-4)
    assert res['leg_deltas'][-1]['cumulative_expected_losses'] == pytest.approx(0.9801, abs=1e-4)
    # existing fields unchanged
    assert res['n_legs'] == 4 and res['valid'] is True and 'combined_decimal_odds' in res


def test_expected_loss_cap_exceeded_warns_without_changing_valid():
    legs = [{'pick': f'T{i}', 'game': f'G{i}', 'league': 'NFL', 'odds': -110, 'p': 0.55} for i in range(3)]
    res = build_parlay(legs)
    assert res['expected_losses'] == pytest.approx(1.35)
    assert res['within_expected_loss_cap'] is False
    assert any('exceed the combo cap' in w for w in res['guardrail_warnings'])
    assert res['valid'] is True
    assert not any('combo cap' in w for w in res['warnings'])


def test_eight_leg_soft_cap_warning():
    legs = [{'pick': f'T{i}', 'game': f'G{i}', 'league': 'NFL', 'odds': -2000, 'p': 0.95} for i in range(9)]
    g = build_parlay(legs)['expected_loss_guardrail']
    assert g['over_soft_leg_cap'] is True
    assert any('8-leg soft cap' in w for w in g['warnings'])
    eight = build_parlay(legs[:8])['expected_loss_guardrail']
    assert eight['over_soft_leg_cap'] is False


def test_duplicate_game_warning():
    legs = [
        {'pick': 'Bengals ML', 'game': 'CIN @ IND', 'league': 'NFL', 'odds': -300, 'p': 0.79},
        {'pick': 'Bengals -7.5', 'game': 'CIN @ IND', 'league': 'NFL', 'market': 'spread', 'odds': -110, 'p': 0.52},
    ]
    g = build_parlay(legs)['expected_loss_guardrail']
    assert g['one_leg_per_game'] is False and g['duplicate_games'] == ['cin @ ind']
    assert any('one leg per game' in w for w in g['warnings'])


def test_probability_falls_back_to_implied_odds():
    res = build_parlay([{'pick': 'A', 'game': 'A @ B', 'league': 'NFL', 'odds': -150}])
    assert res['leg_deltas'][0]['p_source'] == 'implied_from_american_odds'
    assert res['leg_deltas'][0]['p'] == pytest.approx(0.6, abs=1e-4)
    missing = build_parlay([{'pick': 'A', 'game': 'A @ B', 'league': 'NFL'}])
    assert missing['expected_losses'] is None and missing['within_expected_loss_cap'] is None


def test_api_parlay_exposes_guardrail():
    code, res = _post('/api/parlay', {'legs': TOP4, 'stake': 10})
    assert code == 200
    for k in ('expected_losses', 'within_expected_loss_cap', 'max_legs_soft_cap', 'leg_deltas',
              'guardrail_warnings', 'expected_loss_guardrail'):
        assert k in res, k
    assert res['expected_losses'] == pytest.approx(0.9801, abs=1e-4)
    assert res['valid'] is True


def test_parlay_slip_ui_has_guardrail_meter():
    _, doc = _get('/')
    assert 'slip-guard' in doc and 'Expected-loss guardrail' in doc


def test_live_tuning_v2_untouched_by_gates():
    import subprocess
    out = subprocess.run(['git', 'status', '--short', 'tuning_v2'], cwd=ROOT, capture_output=True, text=True).stdout
    assert out.strip() == ''


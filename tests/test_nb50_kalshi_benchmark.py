"""NB-50: Kalshi Benchmark archive tab (/kalshi-benchmark) + /api/kalshi-benchmark. Separate from /record and tuning_v2."""
from __future__ import annotations

import hashlib
import json
import re
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from web_service import Handler

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / 'data' / 'kalshi_benchmark_archive.json'
TUNING = ROOT / 'tuning_v2' / 'config' / 'tuning_v2.json'
RECORD = ROOT / 'qiso' / 'record.py'


def _req(path):
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{server.server_port}{path}', timeout=120) as resp:
                return resp.status, resp.read().decode('utf-8')
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode('utf-8')
    finally:
        server.shutdown()
        server.server_close()


def _sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


def _doc():
    return json.loads(ARCHIVE.read_text(encoding='utf-8'))


def test_archive_copy_matches_counts():
    d = _doc()
    assert d['counts']['predictions'] == len(d['predictions'])
    assert d['counts']['shadow_price_store'] == len(d['shadow_price_store'])
    assert d['counts']['paper_parlays'] == len(d['paper_parlays'])
    assert d['counts']['combos_settled'] == len(d['combos_settled'])


def test_kalshi_benchmark_page():
    d = _doc()
    before = (_sha(TUNING), _sha(RECORD), _sha(ARCHIVE))
    status, body = _req('/kalshi-benchmark')
    assert status == 200
    assert 'Kalshi Benchmark Archive — Separate from QISO /record W-L Totals &amp; Live tuning_v2 Weights' in body
    for label in ('Tracked', 'Shadow', 'Baseline', 'Unvalidated'):
        assert f'>{label}<' in body, label
    assert 'paper-2026-12-26-4L-top4' in body
    c = d['counts']
    for v in (c['predictions'], c['shadow_price_store'], c['paper_parlays'], c['combos_settled'],
              d['algorithm_backtest']['kalshi']['n_test']):
        assert f'<b>{v:,}</b>' in body, v
    for sec in ('kb-parlays', 'kb-combos', 'kb-equations', 'kb-backtest', 'kb-archive'):
        assert f'id="{sec}"' in body, sec
    assert d['probability_change_equations']['logit_update'] in body
    for combo in d['combos_settled']:
        assert combo['position_id'] in body
    # nav tab present, active, and the existing coloured tabs are preserved
    assert 'href="/kalshi-benchmark">KALSHI BENCHMARK</a>' in body
    assert 'kalshi-bench-tab active' in body
    assert 'HUMAN INTUITION' in body and 'href="/injuries"' in body and 'pros-glow' in body
    # initial archive render is bounded for mobile
    tbody = re.search(r'id="kb-archive-table">.*?<tbody>(.*?)</tbody>', body, re.S).group(1)
    assert 0 < tbody.count('<tr>') <= 30
    assert (_sha(TUNING), _sha(RECORD), _sha(ARCHIVE)) == before


def test_kalshi_benchmark_api():
    d = _doc()
    status, body = _req('/api/kalshi-benchmark')
    assert status == 200
    p = json.loads(body)
    s = p['summary']
    assert s['counts'] == d['counts']
    assert s['date_range'] == d['date_range']
    assert s['walk_forward_backtest_games'] == d['algorithm_backtest']['kalshi']['n_test']
    assert s['separate_from_record'] is True and s['separate_from_tuning_v2'] is True
    ids = [x['parlay_id'] for x in p['sections']['paper_parlays']]
    assert 'paper-2026-12-26-4L-top4' in ids
    assert len(p['sections']['archive_rows']) == len(d['predictions']) + len(d['shadow_price_store'])
    assert p['sections']['probability_change_equations'] == d['probability_change_equations']
    pb = s['predictions_breakdown']
    assert pb['tracked'] + pb['shadow'] == len(d['predictions'])


def test_record_unchanged_and_nav_on_other_pages():
    status, rec = _req('/record')
    assert status == 200
    assert 'Kalshi Benchmark Archive' not in rec
    assert 'paper-2026-12-26-4L-top4' not in rec
    assert 'href="/kalshi-benchmark">KALSHI BENCHMARK</a>' in rec
    assert rec.count('href="/kalshi-benchmark"') == 1
    for path in ('/intuition', '/injuries'):
        st, page = _req(path)
        assert st == 200, path
        assert 'href="/kalshi-benchmark"' in page, path

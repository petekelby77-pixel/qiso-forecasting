"""NB-30: /versus route, Human vs Model sidebar tab, collapsed details, tightened homepage."""
import threading
import urllib.request
from http.server import ThreadingHTTPServer

from web_service import Handler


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


def test_versus_route_ok():
    code, doc = _get('/versus')
    assert code == 200
    assert 'Human vs. Model' in doc
    assert 'rcr_human_vs_model_v1' in doc
    assert 'YOU (HUMAN)' in doc and 'QISO MODEL' in doc
    assert 'id="slip-pill"' not in doc or 'PARLAY SLIP' in doc  # slip is injected client-side


def test_versus_games_are_real_lined_games():
    from qiso.versus import lined_games
    lg = lined_games()
    for g in lg['games']:
        assert g['qiso_pick'] in (g['away'], g['home'])
        assert g['other'] in (g['away'], g['home']) and g['other'] != g['qiso_pick']


def test_home_has_versus_tab_and_folds():
    code, doc = _get('/classic')
    assert code == 200
    assert 'href="/versus"' in doc
    assert 'How CLV works' in doc
    for fid in ('fold-close-compare', 'fold-quick-summary', 'fold-leagues', 'fold-ledgers'):
        assert f'id="{fid}"' in doc
    assert '<details class="rcr-fold" id="fold-close-compare">' in doc  # closed by default


def test_daily_top_cards_collapse_details():
    code, doc = _get('/daily')
    assert code == 200
    if '<div class="top-card">' in doc:
        assert 'rcr-details-toggle' in doc


def test_daily_report_has_hud_nav_and_back_button():
    code, doc = _get('/daily/report')
    assert code == 200
    assert 'id="rcr-report-nav"' in doc
    assert 'href="/"' in doc and 'href="/daily"' in doc and 'href="/versus"' in doc
    assert 'Back to Home' in doc

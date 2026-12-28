"""NB-41: Human vs Model upgrade (head-to-head scoreboard, live slate Agree/Fade board with sharp splits
and injuries, quick custom pick logger, 1-tap grading) + glowing blue ticker strip replacing the rainbow divider."""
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


def test_versus_keeps_existing_features():
    code, doc = _get('/versus')
    assert code == 200
    assert 'Human vs. Model' in doc
    assert 'rcr_human_vs_model_v1' in doc
    assert 'YOU (HUMAN)' in doc and 'QISO MODEL' in doc
    assert 'sig-perf-vs' in doc                      # Signal-Picker Journal + Performance by Signal
    assert 'SHARE RECAP CARD' in doc.upper()         # Shareable Recap Cards
    assert 'EXPORT CSV' in doc


def test_versus_head_to_head_scoreboard():
    code, doc = _get('/versus')
    assert code == 200
    for marker in ('id="vs-you-streak"', 'id="vs-agree-wr"', 'id="vs-fade-wr"',
                   'Agree-with-QISO win rate', 'Fade-QISO win rate', 'Current streak'):
        assert marker in doc, marker


def test_versus_live_slate_agree_fade_board():
    from qiso.versus import lined_games
    code, doc = _get('/versus')
    assert code == 200
    assert 'Live Slate' in doc and 'id="vs-slate"' in doc
    assert 'FADE (DOG/OPP)' in doc
    games = lined_games()['games']
    assert 'window.RCR_VS_GAMES' in doc
    for g in games:
        assert 'splits_html' in g and 'injury_html' in g and isinstance(g['auto_signals'], list)
        assert set(g['auto_signals']) <= {'Sharp Split', 'Injury Flag', 'High Win %'}
    if games:
        assert ('splits-cell' in doc) or ('Splits: N/A' in doc)
        assert 'inj-cell' in doc
    assert 'RCR_VS_PREFILL' in doc


def test_versus_quick_custom_logger_and_grading():
    code, doc = _get('/versus')
    assert code == 200
    assert 'id="vs-custom"' in doc and 'id="vs-c-pick"' in doc
    for r in ('win', 'loss', 'push', 'pending'):
        assert f'data-log="{r}"' in doc
    assert 'data-r="win"' in doc or 'WIN' in doc
    assert "p.choice === 'custom'" in doc


def test_blue_ticker_replaces_rainbow_on_shared_header():
    from qiso.branding import apply_hud
    for path in ('/classic', '/versus', '/daily', '/record', '/injuries'):
        code, doc = _get(path)
        assert code == 200, path
        assert doc.count('class="rcr-ticker"') == 1, path
        assert 'ROCK CITY READ&ensp;&bull;&ensp;POWERED BY QISO' in doc, path
        assert 'rcr-corner-chip' in doc, path
    out = apply_hud('<html><head></head><body><nav class="topbar"><div class="nav-links"></div></nav></body></html>')
    assert apply_hud(out).count('class="rcr-ticker"') == 1
    from qiso import branding
    assert '#22e568 22%,#f0b849 50%,#ff3b3b' not in branding.HUD_CSS
    assert 'prefers-reduced-motion:reduce){.topbar .rcr-ticker-track{animation:none' in branding.NB41_TICKER_CSS
    # bronze chip size unchanged from NB-40
    assert '.topbar .rcr-corner-chip img{display:block;height:44px' in branding.NB39_CSS

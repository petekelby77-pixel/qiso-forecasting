"""NB-39: gold-bronze RCR logo as the top-right corner chip and the hero banner on every page."""
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

PAGES = ('/', '/daily', '/daily/report', '/record', '/pros-picks', '/opening-lines', '/bankroll', '/simulator', '/versus')


def _serve():
    import web_service
    server = ThreadingHTTPServer(('127.0.0.1', 0), web_service.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _get(server, path):
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{server.server_port}{path}', timeout=60) as resp:
            return resp.status, resp.headers.get('Content-Type'), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get('Content-Type'), e.read()


def test_bronze_logo_is_served():
    server = _serve()
    try:
        code, ctype, body = _get(server, '/static/rcr-bronze-logo.jpg')
        assert code == 200 and ctype == 'image/jpeg'
        assert body[:3] == b'\xff\xd8\xff'
    finally:
        server.shutdown()


@pytest.mark.parametrize('path', PAGES)
def test_pages_have_top_right_chip_and_bronze_hero(path):
    server = _serve()
    try:
        code, _, page = _get(server, path)
        assert code == 200, path
        text = page.decode('utf-8')
        import re
        navs = re.findall(r'<nav class="topbar">(.*?)</nav>', text, re.S)
        assert navs, path
        for nav in navs:  # every top HUD bar gets exactly one chip, after the nav pills (right side)
            assert nav.count('class="rcr-corner-chip"') == 1, path
            assert nav.index('class="rcr-corner-chip"') > nav.index('<div class="nav-links">'), path
        assert '<a class="rcr-corner-chip" href="/"' in text, path
        assert 'id="rcr-nb39-css"' in text, path
        assert 'src="/static/rcr-qiso-logo.jpg"' not in text, path
        if 'id="site-logo"' in text:
            assert 'class="site-logo" ' in text and 'src="/static/rcr-bronze-logo.jpg"' in text, path
        assert 'https://qiso-forecasting.onrender.com/static/rcr-bronze-logo.jpg' in text, path
    finally:
        server.shutdown()


def test_apply_nb39_is_idempotent():
    from qiso.branding import apply_nb39_logo
    doc = ('<html><head></head><body><nav class="topbar"><div class="brand"><strong>Rock City Read</strong></div>'
           '<div class="nav-links"><a class="nav-link" href="/">Home</a></div></nav>'
           '<img class="site-logo" src="/static/rcr-qiso-logo.jpg" alt="RCR Rock City Read — Powered by QISO" '
           'width="1080" height="605" decoding="async"></body></html>')
    out = apply_nb39_logo(doc)
    assert out.count('class="rcr-corner-chip"') == 1
    assert 'src="/static/rcr-qiso-logo.jpg"' not in out
    assert 'width="1500" height="858"' in out
    assert apply_nb39_logo(out) == out

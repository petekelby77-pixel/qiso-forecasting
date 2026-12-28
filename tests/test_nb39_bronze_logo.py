"""NB-39: gold-bronze RCR logo as the top-right corner chip (NB-40: hero banner back to the original neon-chip logo)."""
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
def test_pages_have_top_right_bronze_chip_and_original_hero(path):
    server = _serve()
    try:
        code, _, page = _get(server, path)
        assert code == 200, path
        text = page.decode('utf-8')
        if path == '/':
            assert '<a class="rcr-corner-chip" href="/"' in text
            header = text.split('<header class="header">', 1)[1].split('</header>', 1)[0]
            assert header.count('class="rcr-corner-chip"') == 1
            assert 'src="/static/rcr-bronze-logo.jpg"' in header
            assert 'https://qiso-forecasting.onrender.com/static/rcr-qiso-logo.jpg' in text
            code, _, page = _get(server, '/classic')
            assert code == 200
            text = page.decode('utf-8')
        import re
        navs = re.findall(r'<nav class="topbar">(.*?)</nav>', text, re.S)
        assert navs, path
        for nav in navs:  # every top HUD bar gets exactly one chip, after the nav pills (right side)
            assert nav.count('class="rcr-corner-chip"') == 1, path
            assert nav.index('class="rcr-corner-chip"') > nav.index('<div class="nav-links">'), path
        assert '<a class="rcr-corner-chip" href="/"' in text, path
        assert 'id="rcr-nb39-css"' in text, path
        # NB-40 (Peter): bronze logo only in the top-right chip; hero + OG preview are the original neon-chip logo.
        assert 'src="/static/rcr-bronze-logo.jpg"' in navs[0] or any('src="/static/rcr-bronze-logo.jpg"' in n for n in navs), path
        if 'id="site-logo"' in text:
            assert 'src="/static/rcr-qiso-logo.jpg"' in text, path
            assert 'src="/static/rcr-bronze-logo.jpg"' not in text.split('id="site-logo"', 1)[1][:400], path
        assert 'https://qiso-forecasting.onrender.com/static/rcr-qiso-logo.jpg' in text, path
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
    assert 'src="/static/rcr-qiso-logo.jpg"' in out  # NB-40: original hero kept
    assert 'width="1500" height="858"' in out
    assert apply_nb39_logo(out) == out

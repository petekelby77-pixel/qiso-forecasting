"""NB-40: Injury Report page (/injuries), hospital-red INJURY REPORT nav tab, graceful missing feeds."""
import json
import shutil
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pandas as pd
import pytest

PAGES = ('/', '/daily', '/record', '/pros-picks', '/opening-lines', '/injuries')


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


def test_injuries_page_returns_200_with_cards():
    server = _serve()
    try:
        code, ctype, body = _get(server, '/injuries')
        html = body.decode('utf-8')
        assert code == 200 and 'text/html' in ctype
        assert 'Injury Report' in html
        assert 'class="ir-card' in html
        assert 'rcr-corner-chip' in html  # NB-39 bronze chip kept
        assert 'Feed coverage' in html
        code, ctype, body = _get(server, '/api/injury-report')
        assert code == 200
        data = json.loads(body)
        assert 'games' in data and 'kpis' in data
    finally:
        server.shutdown()


@pytest.mark.parametrize('path', PAGES)
def test_injury_nav_tab_on_shared_pages(path):
    server = _serve()
    try:
        code, _, body = _get(server, path)
        html = body.decode('utf-8')
        assert code == 200
        if path == '/':
            assert html.count('href="/injuries"') >= 2
            assert 'Open full Injury Report' in html
            nav = html.split('<div class="nav-links">', 1)[1].split('</div>', 1)[0]
            assert 'nav-link inj-tab' in nav and 'INJURY REPORT' in nav
            assert 'class="inj-cross"' in nav and 'fill="#ef4444"' in nav
            return
        assert html.count('href="/injuries"') == 1
        assert 'nav-link inj-tab' in html and 'INJURY REPORT' in html
        assert 'class="inj-cross"' in html
        # placed right after the Win-Loss tab
        nav = html.split('<div class="nav-links">', 1)[1].split('</div>', 1)[0]
        assert nav.index('href="/record"') < nav.index('href="/injuries"')
    finally:
        server.shutdown()


def test_real_injury_cards_and_status_pills():
    from qiso import injury_report as IR
    rep = IR.build_report()
    doc = IR.render_injury_report_page(rep)
    with_data = [g for g in rep['games'] if g['has_data']]
    if with_data:
        assert 'ir-pill' in doc
        top = with_data[0]
        assert top['outs'] == max(g['outs'] for g in with_data)
        assert top['away'] in doc and top['home'] in doc
    for g in rep['games']:
        for p in g['away_players'] + g['home_players']:
            assert p['player']


def test_missing_feeds_are_handled(tmp_path):
    from qiso import injury_adjust as IA
    from qiso import injury_report as IR
    picks = tmp_path / 'picks'
    picks.mkdir()
    src = IR.latest_picks()[0]
    assert src is not None
    shutil.copy(src, picks / src.name)
    empty_inj = tmp_path / 'inj'  # no ESPN CSVs at all (fresh deploy)
    empty_inj.mkdir()
    rep = IR.build_report(picks_dir=picks, inj_dir=empty_inj)
    doc = IR.render_injury_report_page(rep)
    assert 'Feed coverage' in doc
    assert not any(v['live'] for v in rep['coverage'].values())
    # confirmed outs saved in the picks file are still shown, labeled as such
    df = pd.read_csv(picks / src.name)
    if (df.get('inj_status') == 'ADJUSTED').any():
        assert any(g['has_data'] for g in rep['games'])
        assert 'not cached yet' in doc
    # no slate at all
    rep2 = IR.build_report(picks_dir=tmp_path / 'none', inj_dir=empty_inj)
    assert rep2['games'] == []
    assert 'No slate found' in IR.render_injury_report_page(rep2)


def test_nav_injection_is_idempotent():
    from qiso.branding import apply_nb40_injury_nav
    doc = '<html><head></head><body><div class="nav-links"><a class="nav-link" href="/record">Win-Loss</a></div></body></html>'
    once = apply_nb40_injury_nav(doc)
    twice = apply_nb40_injury_nav(once)
    assert once == twice and once.count('href="/injuries"') == 1
    assert 'rcr-nb40-nav-css' in once

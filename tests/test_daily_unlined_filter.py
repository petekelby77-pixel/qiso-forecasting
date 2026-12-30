"""Unlined / non-D1 exhibition filter for the /daily top cards, plus the RCR site logo."""
import re
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pandas as pd
import pytest

import live_board
from live_board import is_unlined, render_live_board
from qiso.clv_badges import inject_daily_clv


def _row(sport, away, home, prob, lined=True, **kw):
    base = dict(as_of='2026-12-19', sport=sport, event_id=f'{away}-{home}', start_pt='2026-12-19 13:00 PST',
                away=away, home=home, pick=home, pick_prob=prob, game_state='pre',
                market_ml_home=-200 if lined else None, market_ml_away=170 if lined else None,
                market_home_spread=-5.5 if lined else None, market_total=140.5 if lined else None)
    base.update(kw)
    return base


def _slate():
    return [
        _row('cbb', 'Montreat Cavaliers', 'Elon Phoenix', 0.9994, lined=False),
        _row('cbb', "St. Joseph's Brooklyn Bears", 'Yale Bulldogs', 0.9983, lined=False),
        _row('cbb', 'La Sierra Golden Eagles', 'Cal State Northridge Matadors', 0.9980, lined=False),
        _row('cbb', 'Coppin State Eagles', "Saint Joseph's Hawks", 1.0, lined=False),
        _row('cbb', 'Arkansas Razorbacks', 'Arizona Wildcats', 0.7559),
        _row('cfb', 'South Dakota Coyotes', 'South Dakota State Jackrabbits', 0.7429),
        _row('nfl', 'Seattle Seahawks', 'Philadelphia Eagles', 0.6923, pick='Seattle Seahawks'),
        _row('nfl', 'Chicago Bears', 'Buffalo Bills', 0.6827),
        _row('nhl', 'San Jose Sharks', 'Vancouver Canucks', 0.6536, pick='San Jose Sharks'),
    ]


def _render(tmp_path, rows):
    csv = tmp_path / 'picks-2026-12-19.csv'
    pd.DataFrame(rows).to_csv(csv, index=False)
    return render_live_board(csv, tmp_path / 'board.html').read_text()


def _top_cards(doc):
    grid = re.search(r'<div class="top-grid">(.*?)</div>\s*<h2', doc, re.S).group(1)
    return re.findall(r'<div class="matchup">(.*?)</div>', grid)


def test_is_unlined_detects_missing_lines():
    assert is_unlined(_row('cbb', 'A', 'B', 0.99, lined=False))
    assert not is_unlined(_row('nfl', 'A', 'B', 0.6))
    # a game with only a total (no ML/spread) still counts as lined
    assert not is_unlined(_row('cbb', 'A', 'B', 0.6, lined=False, market_total=150.5))
    assert is_unlined(_row('cbb', 'A', 'B', 0.6, lined=False, market_total='nan', market_ml_home=''))


def test_unlined_high_prob_games_excluded_from_top_cards(tmp_path):
    doc = _render(tmp_path, _slate())
    cards = _top_cards(doc)
    joined = ' '.join(cards)
    for name in ('Elon', 'Yale', 'Northridge', 'Montreat', 'La Sierra', 'Coppin'):
        assert name not in joined
    assert len(cards) == 4


def test_lined_games_fill_top_cards_in_priority_order(tmp_path):
    cards = _top_cards(_render(tmp_path, _slate()))
    assert cards == [
        'Arkansas Razorbacks @ Arizona Wildcats',
        'South Dakota Coyotes @ South Dakota State Jackrabbits',
        'Seattle Seahawks @ Philadelphia Eagles',
        'Chicago Bears @ Buffalo Bills',
    ]


def test_unlined_games_remain_accessible_lower_on_page(tmp_path):
    doc = _render(tmp_path, _slate())
    details = re.search(r'<details class="unlined-section" id="unlined-games">(.*?)</details>', doc, re.S)
    assert details, 'collapsed unlined section missing'
    assert 'Unlined / Non-D1 games (4)' in details.group(1)
    for name in ('Montreat Cavaliers @ Elon Phoenix', 'Yale Bulldogs', 'Cal State Northridge Matadors'):
        assert name in details.group(1)
    # section sits below the top cards
    assert doc.index('id="unlined-games"') > doc.index('<div class="top-grid">')
    # full upcoming table still lists them, badged
    table = re.search(r'<table id="upcoming-table">(.*?)</table>', doc, re.S).group(1)
    assert 'Montreat Cavaliers @ Elon Phoenix <span class="badge unlined">Unlined / Non-D1</span>' in table
    assert table.count('data-unlined="1"') == 4
    assert 'Arkansas Razorbacks @ Arizona Wildcats</td>' in table


def test_clv_injection_still_works_with_badges(tmp_path):
    doc = _render(tmp_path, _slate())
    inj = inject_daily_clv(doc, slate_date='2026-12-19')
    assert inj.count('data-clv-status') >= 9
    assert "St. Joseph&#x27;s Brooklyn Bears @ Yale Bulldogs <span class=\"badge unlined\">" in inj


def test_no_unlined_section_when_all_games_lined(tmp_path):
    doc = _render(tmp_path, [r for r in _slate() if not is_unlined(r)])
    assert 'id="unlined-games"' not in doc


def test_committed_dec19_board_top_cards_are_lined():
    from pathlib import Path
    board = Path(live_board.__file__).resolve().parent / 'reports/daily/live_board.html'
    if not board.is_file():
        pytest.skip('no committed board')
    cards = ' '.join(_top_cards(board.read_text()))
    for name in ('Elon', 'Yale', 'Northridge'):
        assert name not in cards


def _serve():
    import web_service
    server = ThreadingHTTPServer(('127.0.0.1', 0), web_service.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _get(server, path):
    url = f'http://127.0.0.1:{server.server_port}{path}'
    try:
        with urllib.request.urlopen(url, timeout=20) as resp:
            return resp.status, resp.headers.get('Content-Type'), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get('Content-Type'), e.read()


def test_logo_route_and_pages_reference_logo():
    server = _serve()
    try:
        code, ctype, body = _get(server, '/static/rcr-qiso-logo.jpg')
        assert code == 200 and ctype == 'image/jpeg'
        assert body[:3] == b'\xff\xd8\xff' and len(body) < 150_000
        assert _get(server, '/static/rcr-banner-alt.jpg')[0] == 200
        assert _get(server, '/static/../web_service.py')[0] == 404
        assert _get(server, '/static/nope.jpg')[0] == 404
        code, _, page = _get(server, '/')
        assert code == 200
        home = page.decode('utf-8')
        # The current homepage uses the bronze chip wordmark in the command-center header.
        assert 'src="/static/rcr-bronze-logo.jpg"' in home
        assert 'Rock City Read' in home and 'POWERED BY QISO' in home
        assert home.index('class="header"') < home.index('<main>')
        code, _, page = _get(server, '/daily')
        assert code == 200
        daily = page.decode('utf-8')
        assert 'src="/static/rcr-qiso-logo.jpg"' in daily
        assert 'alt="RCR Rock City Read — Powered by QISO"' in daily
    finally:
        server.shutdown()


def test_report_page_gets_logo_and_theme_at_serve_time():
    from qiso.branding import apply_branding
    old = '<html><head><style>body{background:#000}</style></head><body><main><h1>Report</h1></main></body></html>'
    out = apply_branding(old)
    assert 'src="/static/rcr-qiso-logo.jpg"' in out and '--rcr-gold' in out
    assert apply_branding(out) == out  # idempotent
    server = _serve()
    try:
        code, _, page = _get(server, '/daily/report')
        assert code == 200
        text = page.decode('utf-8')
        assert 'src="/static/rcr-qiso-logo.jpg"' in text and '--rcr-gold' in text
        assert text.count('id="site-logo"') == 1
        daily = _get(server, '/daily')[2].decode('utf-8')
        assert daily.count('id="site-logo"') == 1
    finally:
        server.shutdown()

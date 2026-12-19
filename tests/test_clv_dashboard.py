"""CLV badges on the QISO dashboard (qiso/clv_badges.py + web_service routes)."""
import json
import sqlite3
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from qiso import clv_badges as cb
from qiso.clv_tracker import CLVTracker

NO_DB = '/nonexistent/clv.sqlite'
NO_LOCKED = '/nonexistent/locked_picks.json'

BOARD = '''<!doctype html><html><head><style>body{}</style></head><body><main>
<h1>Today's Top Picks</h1>
<p class="muted">Slate date: {date} · 3 upcoming active games</p>
<div class="top-grid"><div class="top-card"><div class="row-between"><strong>NBA</strong><span class="badge high">High</span></div><div class="matchup">Golden State Warriors @ Toronto Raptors</div><div class="pick-call">Pick: <strong>Golden State Warriors</strong> (70%)</div><div class="muted">Research / pass </div></div></div>
<table id="upcoming-table"><tbody>
<tr data-league="NBA" data-top="1"><td><strong>NBA</strong></td><td>Golden State Warriors @ Toronto Raptors</td><td><strong>Golden State Warriors</strong></td><td><span class="badge high">High</span></td><td>Over (lean) (227.2 vs 224.5)</td><td>—</td><td>—</td><td class="muted">—</td></tr>
<tr data-league="NBA" data-top="0"><td><strong>NBA</strong></td><td>Nowhere Team @ Elsewhere Team</td><td><strong>Nowhere Team</strong></td><td><span class="badge low">Low</span></td><td>—</td><td>—</td><td>—</td><td class="muted">—</td></tr>
</tbody></table>
</main></body></html>'''


def _badge(**kw):
    kw.setdefault('db_path', NO_DB)
    kw.setdefault('locked_path', NO_LOCKED)
    return cb.get_pick_clv_badge(**kw)


def _history_for(game, sport='NBA', date='2026-12-18'):
    return [r for r in cb.load_history() if r.get('game') and sport == r.get('sport')]


def test_history_summary_loaded_and_clean():
    recs = cb.load_history()
    assert len(recs) > 1000
    blob = json.dumps(recs).lower()
    for bad in ('/workspace', 'bankroll', 'stake', 'password', 'token'):
        assert bad not in blob


def test_positive_clv_green_badge():
    hist = [{'src': 'daily', 'id': '1', 'sport': 'NBA', 'date': '2026-12-18', 'game': 'Warriors @ Raptors',
             'type': 'winner', 'pick': 'Warriors win', 'market': 'spread', 'unit': 'pts', 'clv': 4.0,
             'close_src': 'DraftKings'}]
    b = _badge(game='Golden State Warriors @ Toronto Raptors', sport='NBA', pick_type='winner',
               pick='Golden State Warriors', date='2026-12-18', event_id='1', history=hist)
    assert b['status'] == 'positive' and b['css_class'] == 'clv-pos'
    h = cb.render_clv_badge(b)
    assert 'clv-pos' in h and 'Beat close +4.0 pts' in h


def test_negative_clv_red_badge():
    hist = [{'src': 'ledger', 'id': '2', 'sport': 'NBA', 'date': '2026-12-16', 'game': 'A Team @ B Team',
             'type': 'winner', 'pick': 'B Team win', 'market': 'moneyline', 'unit': 'prob_pts', 'clv': -2.1,
             'close_src': 'Kalshi'}]
    b = _badge(game='A Team @ B Team', sport='NBA', pick='B Team', date='2026-12-16', event_id='2', history=hist)
    assert b['status'] == 'negative' and b['css_class'] == 'clv-neg'
    h = cb.render_clv_badge(b)
    assert 'clv-neg' in h and 'Missed close \u22122.1%' in h


def test_zero_clv_neutral_badge():
    b = cb.badge_from_clv(0.0, 'pts')
    assert b['status'] == 'neutral' and b['css_class'] == 'clv-even'
    h = cb.render_clv_badge(b)
    assert 'clv-even' in h and 'Matched close (0.0)' in h


def test_opposite_side_flips_clv():
    hist = [{'src': 'daily', 'id': '3', 'sport': 'CFB', 'date': '2026-12-18', 'game': 'Indiana @ BYU',
             'type': 'winner', 'pick': 'Indiana win', 'market': 'spread', 'unit': 'pts', 'clv': -3.0},
            {'src': 'daily', 'id': '3', 'sport': 'CFB', 'date': '2026-12-18', 'game': 'Indiana @ BYU',
             'type': 'total', 'pick': 'Under 44.5', 'market': 'total', 'unit': 'pts', 'clv': 1.0}]
    b = _badge(game='Indiana Hoosiers @ BYU Cougars', sport='CFB', pick='BYU Cougars', date='2026-12-18',
               event_id='3', history=hist)
    assert b['clv'] == 3.0 and b['flipped'] is True
    t = _badge(game='Indiana Hoosiers @ BYU Cougars', sport='CFB', pick_type='total', pick='Over',
               date='2026-12-18', event_id='3', history=hist)
    assert t['clv'] == -1.0 and t['status'] == 'negative'


def test_pregame_pick_is_pending_never_fabricated():
    b = _badge(game='Nowhere Team @ Elsewhere Team', sport='NBA', pick='Nowhere Team',
               date='2099-01-01', event_id='nope', started=False, history=[])
    assert b['status'] == 'pending' and b['css_class'] == 'clv-pending'
    assert b['clv'] is None and b['label'] == 'CLV: pending close'
    html = cb.inject_daily_clv(BOARD.replace('{date}', '2099-01-01'))
    assert 'CLV: pending close' in html
    assert 'Beat close' not in html.split('id="clv-tracker"')[0]


def test_finished_pick_without_close_is_unavailable():
    b = _badge(game='Nowhere Team @ Elsewhere Team', sport='NBA', pick='Nowhere Team',
               date='2026-12-01', event_id='nope', started=True, history=[])
    assert b['status'] == 'unavailable' and b['clv'] is None


def test_live_tracker_sqlite_used_when_closed(tmp_path):
    db = tmp_path / 'clv.sqlite'
    t = CLVTracker(db)
    t.record_pick('NBA', '777', 'spread', 'Home', pick_spread=-3.5)
    t.record_pick('NBA', '778', 'spread', 'Home', pick_spread=-3.5)
    t.record_close('NBA', '777', 'spread', 'Home', close_spread=-5.5)
    t.close()
    b = cb.get_pick_clv_badge('Away @ Home', 'NBA', 'winner', 'Home', event_id='777',
                              db_path=db, locked_path=NO_LOCKED, history=[])
    assert b['source'] == 'clv_tracker' and b['clv'] == 2.0 and b['status'] == 'positive'
    # recorded but not closed -> never fabricate
    b2 = cb.get_pick_clv_badge('Away @ Home', 'NBA', 'winner', 'Home', event_id='778', started=False,
                               db_path=db, locked_path=NO_LOCKED, history=[])
    assert b2['status'] == 'pending' and b2['clv'] is None


def test_locked_picks_live_clv(tmp_path):
    lp = tmp_path / 'locked_picks.json'
    lp.write_text(json.dumps([
        {'event_id': '900', 'league': 'NFL', 'game': 'Chicago Bears @ Buffalo Bills', 'pick': 'Buffalo Bills',
         'market': 'spread', 'original_line': -5.5, 'closing_line': -11.0, 'status': 'locked'},
        {'event_id': '901', 'league': 'NFL', 'game': 'A @ B', 'pick': 'B', 'market': 'spread',
         'original_line': -5.5, 'status': 'locked'},
    ]))
    b = cb.get_pick_clv_badge('Chicago Bears @ Buffalo Bills', 'NFL', 'winner', 'Buffalo Bills', event_id='900',
                              db_path=NO_DB, locked_path=lp, history=[])
    assert b['source'] == 'locked_picks' and b['clv'] == 5.5 and b['status'] == 'positive'
    b2 = cb.get_pick_clv_badge('A @ B', 'NFL', 'winner', 'B', event_id='901', started=False,
                               db_path=NO_DB, locked_path=lp, history=[])
    assert b2['status'] == 'pending'


def test_real_historical_badges_on_daily_board():
    html = cb.inject_daily_clv(BOARD.replace('{date}', '2026-12-18'))
    assert 'clv-badge' in html and '.clv-pos{' in html and '.clv-neg{' in html
    assert 'id="clv-tracker"' in html
    assert html.count('data-clv-status') >= 4  # card + 2 winner cells + 1 O/U cell + tracker list
    # idempotent
    assert cb.inject_daily_clv(html) == html


def test_summary_and_section():
    s = cb.get_dashboard_clv_summary()
    assert s['overall']['n'] > 1000
    assert 0 <= s['overall']['beat_rate_pct'] <= 100
    sec = cb.render_clv_section(s)
    assert 'CLV Tracker' in sec and 'clv-badge' in sec
    json.dumps(s)


HOME = ('<html><head><style>x{}</style></head><body><main><section class="first-screen" id="first-screen">'
        '<ol class="four-lines"><li id="line-1">a</li><li id="line-2">b</li><li id="line-3">c</li>'
        '<li id="line-4">d</li></ol></section><div id="full-dashboard" class="hidden-dash"></div></main></body></html>')


def test_home_injection_keeps_four_lines():
    out = cb.inject_home_clv(HOME)
    assert out.count('<li id="line-') == 4
    assert out.index('id="first-screen"') < out.index('id="clv-tracker"') < out.index('id="full-dashboard"')


def _serve():
    server = ThreadingHTTPServer(('127.0.0.1', 0), __import__('web_service').Handler)
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    return server, th


def _get(server, path):
    with urllib.request.urlopen(f'http://127.0.0.1:{server.server_port}{path}') as r:
        return r.status, r.headers.get('Content-Type'), r.read()


def test_api_clv_returns_200_json():
    server, th = _serve()
    try:
        code, ctype, body = _get(server, '/api/clv')
        assert code == 200 and 'application/json' in ctype
        d = json.loads(body)
        assert 'overall' in d and 'picks' in d and 'recent' in d
        assert all(p['status'] in ('positive', 'negative', 'neutral') for p in d['picks'])
    finally:
        server.shutdown(); server.server_close(); th.join()


def test_daily_and_home_routes_have_clv_markup():
    server, th = _serve()
    try:
        code, _, body = _get(server, '/daily')
        html = body.decode()
        assert code == 200 and 'clv-badge' in html and 'id="clv-tracker"' in html
        assert '.clv-pos{' in html and '.clv-neg{' in html and '.clv-even{' in html and '.clv-pending{' in html
        code, _, body = _get(server, '/')
        home = body.decode()
        assert code == 200 and 'id="clv-tracker"' in home
        assert home.count('<li id="line-') == 4
        assert home.index('id="first-screen"') < home.index('id="clv-tracker"')
        code, _, body = _get(server, '/daily/report')
        assert code == 200
    finally:
        server.shutdown(); server.server_close(); th.join()

import re
"""NB-31: /record Live Win-Loss Tracker, WIN-LOSS nav/sidebar links, clean ROCK CITY READ brand box,
and cyan-blue homepage Sport Folder cards."""
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from web_service import Handler

ROOT = Path(__file__).resolve().parents[1]
PAGES = ['/', '/daily', '/daily/report', '/versus', '/simulator', '/bankroll', '/lab', '/history', '/record']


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


def test_record_route_ok_with_real_stats():
    code, doc = _get('/record')
    assert code == 200
    for needle in ('Live Win-Loss Tracker', 'Overall Settled Record', 'Current Streak', 'Last 10',
                   'STRAIGHT-UP WINNER ACCURACY', 'MARKET / CLOSING LINE VALUE', 'By-Sport Breakdown',
                   'Daily Rolling Win-Loss Log', 'EXPORT CSV', 'Wins Only', 'Losses Only', 'Beat Close',
                   'Missed Close', 'window.RCR_RECORD', 'slip-pill' if 'slip-pill' in doc else 'Research'):
        assert needle in doc, needle
    assert re.search(r'nav-link active(?: wl-tab)?" href="/record"', doc)


def test_record_numbers_match_graded_ledger():
    """NB-42: /record is rebuilt from the graded prospective ledger, not the frozen CLV summary."""
    import sqlite3
    from qiso.record import record_stats
    from qiso.record_rebuild import build_ledger_records
    live = build_ledger_records()['records']
    st = record_stats()
    assert st['overall']['n'] == len(live) > 0
    assert st['overall']['w'] == sum(r['result'] == 'win' for r in live)
    assert st['overall']['l'] == sum(r['result'] == 'loss' for r in live)
    c = sqlite3.connect(f'file:{ROOT / "data/ledger/prospective.db"}?mode=ro', uri=True)
    n_settled = c.execute('select count(*) from forecasts f join settlements s on s.sport=f.sport and s.event=f.event').fetchone()[0]
    c.close()
    assert st['overall']['n'] == n_settled
    winners = [r for r in st['rows'] if r['type'] == 'winner']
    assert st['winner']['n'] == len(winners) == len(live)
    cp = st['clv']
    assert cp['beat'] + cp['match'] + cp['miss'] == cp['n'] == sum(r['clv'] is not None for r in live)
    assert {s['sport'] for s in st['sports']} == {r['sport'] for r in live}
    assert sum(s['all']['n'] for s in st['sports']) == len(live)


def test_record_page_runs_through_latest_settled_ledger_date_and_labels_other_records():
    from qiso.record import record_stats
    from qiso.record_rebuild import build_ledger_records, clv_summary_record, picks_log_record
    live = build_ledger_records()['records']
    st = record_stats()
    assert st['last'] == max(r['date'] for r in live) >= '2026-12-22'
    _, doc = _get('/record')
    assert st['last'] in doc
    clv, log = clv_summary_record(), picks_log_record()
    assert 'CLV Summary Record' in doc and f"{clv['w']}–{clv['l']}" in doc
    assert 'Graded Picks Log' in doc and f"{log['all']['w']}–{log['all']['l']}" in doc
    assert 'graded prospective ledger' in doc


def test_record_identical_without_gitignored_history(monkeypatch, tmp_path):
    """Production (Render) has no logs/clv_historical_estimate.json; numbers must be the same."""
    from qiso import tools_pages as T
    before = T_stats = __import__('qiso.record', fromlist=['record_stats']).record_stats()
    monkeypatch.setattr(T, 'HIST_PATH', tmp_path / 'missing.json')
    after = __import__('qiso.record', fromlist=['record_stats']).record_stats()
    assert before['overall'] == after['overall'] and before['streak'] == after['streak']


def test_record_page_shows_nonzero_record():
    from qiso.record import record_stats
    o = record_stats()['overall']
    _, doc = _get('/record')
    assert f"{o['w']}\u2013{o['l']}" in doc
    assert o['w'] > 0


def test_win_loss_links_on_all_pages_and_sidebar():
    for p in PAGES:
        code, doc = _get(p)
        assert code == 200, p
        assert 'href="/record"' in doc, p
    _, home = _get('/classic')
    assert '<a class="tool-tab" href="/record">' in home
    assert 'Win-Loss</span></a>' in home


def test_brand_box_without_leading_r():
    for p in PAGES:
        _, doc = _get(p)
        assert 'R · Rock City Read' not in doc, p
        if p == '/':
            assert '<span class="wm-rock">ROCK CITY</span>' in doc
            continue
        assert '<div class="brand"><strong>Rock City Read</strong>' in doc, p


def test_home_sport_folders_cyan_css():
    _, home = _get('/classic')
    assert 'id="rcr-nb31-css"' in home
    assert '#home-sports .home-sport-btn' in home
    assert home.count('class="home-sport-btn"') == 6


def test_parlay_slip_not_floating_and_sfx_resume():
    for p in PAGES:
        _, doc = _get(p)
        assert '#slip-pill{display:none !important}' in doc, p
        assert 'slip-rail-tab' in doc and 'nav-slip-btn' in doc, p
        assert "actx.state === 'suspended'" in doc, p
        assert "addEventListener('pointerdown'" in doc, p
        assert 'renderDrawer is not defined' not in doc

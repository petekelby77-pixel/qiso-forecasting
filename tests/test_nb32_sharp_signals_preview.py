"""NB-32: Sharp Handicapper Picks inside Sharp Action, Signal-Picker Journal on /versus + /history,
and official Rock City Read Open Graph / Twitter link-preview tags on every page."""
import csv
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from web_service import Handler

ROOT = Path(__file__).resolve().parents[1]
PAGES = ['/', '/daily', '/daily/report', '/versus', '/simulator', '/bankroll', '/lab', '/history', '/record']
SIGNALS = ['Edge Size', 'Line Move', 'Injury Flag', 'Sharp Split', 'High Win %', 'CLV Value',
           'Model Confidence', 'External Pick']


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


# ---------------------------------------------------------------- 1. Sharp Handicapper Picks
def test_external_handicappers_csv_loads_real_rows():
    from qiso.handicappers import COLUMNS, load_external_handicappers
    path = ROOT / 'data' / 'external_handicappers.csv'
    assert path.is_file()
    with open(path, newline='', encoding='utf-8') as fh:
        raw = list(csv.DictReader(fh))
    rows = load_external_handicappers()
    assert rows == raw and len(rows) == 8
    assert list(rows[0].keys()) == COLUMNS
    assert {r['source'] for r in rows} == {'stavka.tv'}
    assert all(r['url'].startswith('https://stavka.tv/') for r in rows)
    assert rows[0]['pick'] == 'Boise State +17.5' and rows[0]['decimal_odds'] == '1.90'


def test_sharp_handicapper_panel_renders_inside_sharp_action():
    code, doc = _get('/daily?sport=SHARP')
    assert code == 200
    assert 'id="sharp-panel"' in doc and 'id="sharp-handicappers"' in doc
    assert doc.index('id="sharp-panel"') < doc.index('id="sharp-handicappers"') < doc.index('id="upcoming-table"')
    for needle in ('Sharp Handicapper Picks', 'Tracked External Handicapper Picks', 'Sharp Handicapper Log',
                   'Handicapper W&ndash;L Leaderboard', 'rcr_sharp_handicapper_log_v1', 'Research &amp; tracking only &mdash; not betting advice.',
                   'Boise State +17.5', 'Under 51.5', 'BYU ML', 'Iowa +3.5', 'Miami -7.5', 'Over 63.5',
                   'stavka.tv', 'DraftKings vs Kalshi'):
        assert needle in doc, needle
    assert doc.count('<tr data-hp-result=') == 8
    for badge in ('AGREE', 'FADE', 'NO MATCH'):
        assert f'">{badge}</span>' in doc


def test_handicapper_compare_logic():
    from qiso.handicappers import compare
    games = [{'sport': 'cfb', 'date': '2026-12-19', 'away': 'Boise State Broncos', 'home': 'Texas Longhorns',
              'pick': 'Texas Longhorns', 'pick_prob': 0.5268, 'ats_lean': 'Boise State Broncos +17.5',
              'ou': 'Over (clear)', 'home_spread': -17.5, 'total': 51.5},
             {'sport': 'cfb', 'date': '2026-12-18', 'away': 'Indiana Hoosiers', 'home': 'BYU Cougars',
              'pick': 'BYU Cougars', 'pick_prob': 0.5938, 'ats_lean': 'BYU Cougars +1.5',
              'ou': 'Over (clear)', 'home_spread': 1.5, 'total': 44.5}]
    m = 'Texas Longhorns vs Boise State Broncos'
    assert compare({'matchup': m, 'pick': 'Boise State +17.5'}, games)['badge'] == 'AGREE'
    assert compare({'matchup': m, 'pick': 'Texas -17.5'}, games)['badge'] == 'FADE'
    assert compare({'matchup': m, 'pick': 'Under 51.5'}, games)['badge'] == 'FADE'
    assert compare({'matchup': m, 'pick': 'Over 51.5'}, games)['badge'] == 'AGREE'
    b = 'BYU Cougars vs Indiana Hoosiers'
    assert compare({'matchup': b, 'pick': 'BYU ML'}, games)['badge'] == 'AGREE'
    assert compare({'matchup': b, 'pick': 'Indiana ML'}, games)['badge'] == 'FADE'
    assert compare({'matchup': 'A Team vs B Team', 'pick': 'A Team ML'}, games)['badge'] == 'NO MATCH'


# ---------------------------------------------------------------- 2. Signal-Picker Journal
def test_signal_chips_and_performance_table_on_versus():
    code, doc = _get('/versus')
    assert code == 200
    assert 'id="rcr-signals-vs-js"' in doc and 'id="sig-perf-vs"' in doc
    assert 'Performance by Signal' in doc and 'rcr_signal_pending_v1' in doc
    for s in SIGNALS:
        assert f'data-sig="{s}"' in doc, s
    assert 'Research &amp; tracking only &mdash; not betting advice.' in doc
    assert '<\\/script>' not in doc


def test_signal_chips_and_performance_table_on_history():
    code, doc = _get('/history')
    assert code == 200
    assert 'id="rcr-signals-hist-js"' in doc and 'id="sig-history-journal"' in doc
    assert 'id="sig-perf-hist"' in doc and 'rcr_history_signals_v1' in doc
    assert 'window.RCR_VS_SETTLED' in doc
    for s in SIGNALS:
        assert f'data-sig="{s}"' in doc, s
    assert '<\\/script>' not in doc


# ---------------------------------------------------------------- 3. Link preview tags
def test_link_preview_meta_on_every_page():
    for p in PAGES:
        code, doc = _get(p)
        assert code == 200, p
        for needle in ('<meta property="og:site_name" content="Rock City Read">',
                       '<meta property="og:title" content="Rock City Read',
                       '<meta property="og:type" content="website">',
                       '<meta property="og:image" content="https://qiso-forecasting.onrender.com/static/rcr-bronze-logo.jpg">',
                       '<meta name="twitter:card" content="summary_large_image">',
                       '<meta name="twitter:title" content="Rock City Read',
                       '<meta name="twitter:image" content="https://qiso-forecasting.onrender.com/static/rcr-bronze-logo.jpg">',
                       'Live sports forecasting, closing-line value, sharp signals, and model vs. human tracking'):
            assert needle in doc, (p, needle)
        assert doc.count('property="og:title"') == 1, p
        assert '<title>Rock City Read' in doc, p
        assert 'Rock City Research' not in doc, p
    _, home = _get('/')
    assert '<meta property="og:title" content="Rock City Read · Powered by QISO">' in home
    assert '<meta name="twitter:title" content="Rock City Read · Powered by QISO">' in home


def test_logo_image_served():
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{server.server_port}/static/rcr-qiso-logo.jpg') as resp:
            assert resp.status == 200 and resp.headers['Content-Type'] == 'image/jpeg'
    finally:
        server.shutdown()
        server.server_close()

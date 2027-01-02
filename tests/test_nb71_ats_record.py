"""ATS record + streak on /record."""
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from qiso import ats_record as A

ROOT = Path(__file__).resolve().parents[1]


def test_parse_and_grade():
    assert A.parse_lean('Jacksonville Jaguars -6.5', 'Jacksonville Jaguars', 'Washington Commanders') == ('home', -6.5)
    assert A.parse_lean('Los Angeles Chargers +7', 'Los Angeles Chargers', 'Kansas City Chiefs') == ('home', 7.0)
    assert A.parse_lean('Buffalo Bills +3', 'Miami Dolphins', 'Buffalo Bills') == ('away', 3.0)
    assert A.parse_lean('Some Other Team -3', 'Miami Dolphins', 'Buffalo Bills') is None
    assert A.parse_lean('', 'A', 'B') is None
    # home favored by 6.5, wins by 7 -> cover; wins by 6 -> fails
    assert A.grade('home', -6.5, 27, 20) == 'W'
    assert A.grade('home', -6.5, 26, 20) == 'L'
    # away dog +7, loses by 3 -> covers; loses by 7 -> push
    assert A.grade('away', 7, 24, 21) == 'W'
    assert A.grade('away', 7, 28, 21) == 'P'
    assert A.grade('away', -10, 21, 31) == 'P'


def test_choose_row_prefers_latest_pregame_lean():
    rows = [('d1', {'game_state': 'pre', 'ats_lean': 'A -3'}),
            ('d2', {'game_state': 'pre', 'ats_lean': 'A -4'}),
            ('d3', {'game_state': 'post', 'ats_lean': 'B +9'})]
    row, when = A.choose_row(rows)
    assert row['ats_lean'] == 'A -4' and when == 'pregame'
    row, when = A.choose_row([('d1', {'game_state': 'post', 'ats_lean': 'B +9'})])
    assert when == 'listed_after_start'
    assert A.choose_row([('d1', {'game_state': 'pre', 'ats_lean': ''})]) == (None, '')


def test_streak_ignores_pushes():
    rows = [{'result': r} for r in ['L', 'W', 'P', 'W']]
    assert A.streak(rows) == {'kind': 'W', 'n': 2, 'last10': ['L', 'W', 'W']}
    s = A.summarize(rows)
    assert (s['w'], s['l'], s['p']) == (2, 1, 1)
    assert s['pct'] == 66.7


def test_build_on_fixture(tmp_path):
    (tmp_path / 'data/espn_cache').mkdir(parents=True)
    (tmp_path / 'reports/daily/picks').mkdir(parents=True)
    ledger = {'records': [
        {'id': '1', 'sport': 'NFL', 'date': '2027-01-02', 'start': 'a', 'result': 'win'},
        {'id': '2', 'sport': 'NBA', 'date': '2027-01-02', 'start': 'b', 'result': 'loss'},
        {'id': '3', 'sport': 'CBB', 'date': '2027-01-02', 'start': 'c', 'result': 'win'},
    ]}
    (tmp_path / 'data/record_ledger.json').write_text(json.dumps(ledger))
    (tmp_path / 'reports/daily/picks/picks-2027-01-01.csv').write_text(
        'event_id,home,away,game_state,ats_lean\n'
        '1,Jacksonville Jaguars,Washington Commanders,pre,Jacksonville Jaguars -6.5\n'
        '2,Utah Jazz,Boston Celtics,pre,Utah Jazz +7.5\n'
        '3,Duke,Campbell,pre,\n')
    (tmp_path / 'data/espn_cache/nfl.csv').write_text(
        'event_id,home_score,away_score\n1,26,18\n2,101,120\n3,80,60\n')
    d = A.build(tmp_path)
    assert d['graded'] == 2 and d['skipped'] == 1
    assert d['skipped_by_reason'] == {'no_stored_ats_lean': 1}
    assert (d['overall']['w'], d['overall']['l'], d['overall']['p']) == (1, 1, 0)
    assert d['by_sport']['NFL']['w'] == 1 and d['by_sport']['NBA']['l'] == 1
    html_out = A.section_html(d)
    assert '2 graded ATS leans' in html_out


def test_inject_places_section_after_straight_up_kpis():
    doc = '<main><section class="rec-kpis" aria-label="Overall settled record"></section><section class="rec-lens" aria-label="Two-lens accuracy split">x</section></main>'
    out = A.inject_record_ats(doc)
    assert out.index('Overall settled record') < out.index('id="qiso-ats-record"') < out.index('rec-lens')
    assert A.inject_record_ats(out) == out  # idempotent


def _get(path):
    from web_service import Handler
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{server.server_port}{path}') as resp:
            return resp.status, resp.read().decode('utf-8')
    finally:
        server.shutdown()
        server.server_close()


def test_record_page_shows_ats_section_with_real_numbers():
    d = json.loads((ROOT / 'data/ats_record.json').read_text())
    code, doc = _get('/record')
    assert code == 200
    assert 'id="qiso-ats-record"' in doc
    o = d['overall']
    assert f'>{o["w"]}</span>' in doc and f'>{o["l"]}</span>' in doc
    assert 'Current ATS Streak' in doc and 'Current Streak' in doc
    assert doc.index('Overall settled record') < doc.index('id="qiso-ats-record"')
    assert d['graded'] + d['skipped'] == d['settled_games']

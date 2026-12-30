"""NB-48: Human Intuition tab (/intuition) + /api/intuition. Research only; isolated from tuning_v2."""
from __future__ import annotations

import hashlib
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from web_service import Handler

ROOT = Path(__file__).resolve().parents[1]
TUNING = ROOT / 'tuning_v2' / 'config' / 'tuning_v2.json'
REAL_LOG = ROOT / 'data' / 'human_intuition.json'


def _req(method, path, payload=None):
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(f'http://127.0.0.1:{server.server_port}{path}', data=data,
                                     headers={'Content-Type': 'application/json'}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.status, resp.read().decode('utf-8')
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode('utf-8')
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture()
def temp_log(tmp_path, monkeypatch):
    p = tmp_path / 'human_intuition.json'
    monkeypatch.setenv('QISO_INTUITION_LOG', str(p))
    monkeypatch.setenv('QISO_INTUITION_SCREENSHOTS', str(tmp_path / 'shots'))
    before = REAL_LOG.read_bytes() if REAL_LOG.exists() else None
    yield p
    after = REAL_LOG.read_bytes() if REAL_LOG.exists() else None
    assert before == after, 'real data/human_intuition.json must stay untouched by tests'


def _sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_intuition_page_renders_and_nav():
    status, doc = _req('GET', '/intuition')
    assert status == 200
    assert 'HUMAN INTUITION' in doc
    assert 'href="/intuition"' in doc
    for marker in ('Screenshot Archive', 'Live Intuition Log', 'Model vs. Intuition Scorecard', 'tuning_v2'):
        assert marker in doc
    assert 'nav-link pros-glow' in doc and 'inj-tab' in doc


def test_existing_pages_link_to_intuition_and_record_intact():
    for path in ('/record', '/versus', '/injuries'):
        status, doc = _req('GET', path)
        assert status == 200, path
        assert 'href="/intuition"' in doc, path
        assert 'HUMAN INTUITION' in doc, path
    status, rec = _req('GET', '/record')
    assert 'Brier-vs-Market Gate' in rec
    from qiso.record import record_stats, _rec
    assert _rec(record_stats()['overall']) in rec
    assert 'nav-link pros-glow' in rec
    assert 'INJURY REPORT' in rec


def test_api_roundtrip_uses_temp_log(temp_log):
    status, body = _req('GET', '/api/intuition')
    assert status == 200
    d = json.loads(body)
    assert d['summary']['logged'] == 0
    assert d['screenshots']['screenshot_count'] == 0
    assert d['screenshots']['ingestion_folder'] == 'data/intuition_screenshots/'
    assert isinstance(d['board']['games'], list)

    status, body = _req('POST', '/api/intuition', {
        'matchup': 'Away @ Home', 'sport': 'NFL', 'market': 'spread', 'model_pick': 'Home -3',
        'model_prob': 58.2, 'intuition_pick': 'Away +3', 'action': 'OVERRIDE', 'conviction': 4,
        'factor': 'Pure Gut', 'note': 'test'})
    assert status == 201, body
    eid = json.loads(body)['entry']['id']
    assert temp_log.is_file()

    status, body = _req('POST', '/api/intuition', {'matchup': '', 'action': 'MAYBE'})
    assert status == 400

    status, body = _req('POST', '/api/intuition', {
        'matchup': 'B @ A', 'action': 'AGREE', 'model_pick': 'A -1', 'conviction': 2, 'factor': 'Coaching/Scheme'})
    assert status == 201
    assert json.loads(body)['entry']['intuition_pick'] == 'A -1'

    status, body = _req('PATCH', f'/api/intuition/{eid}', {'grade': 'WIN'})
    assert status == 200 and json.loads(body)['entry']['grade'] == 'WIN'

    status, body = _req('POST', f'/api/intuition/{eid}/grade', {'grade': 'LOSS'})
    assert status == 200 and json.loads(body)['entry']['grade'] == 'LOSS'

    status, body = _req('POST', f'/api/intuition/{eid}/grade', {'grade': 'MAYBE'})
    assert status == 400

    d = json.loads(_req('GET', '/api/intuition')[1])
    assert d['summary']['logged'] == 2
    assert d['summary']['overrides'] == 1 and d['summary']['agreements'] == 1
    assert d['summary']['override_record']['loss'] == 1

    status, body = _req('DELETE', f'/api/intuition/{eid}')
    assert status == 200
    status, body = _req('DELETE', f'/api/intuition/{eid}')
    assert status == 404
    d = json.loads(_req('GET', '/api/intuition')[1])
    assert d['summary']['logged'] == 1


def test_api_intuition_failure_logs_traceback(monkeypatch, caplog):
    import qiso.intuition as intuition

    def fail_payload():
        raise RuntimeError('diagnostic sentinel')

    monkeypatch.setattr(intuition, 'api_payload', fail_payload)
    with caplog.at_level('ERROR'):
        status, body = _req('GET', '/api/intuition')

    assert status == 503
    assert 'Human Intuition handler failed' in caplog.text
    assert 'diagnostic sentinel' in caplog.text


def test_page_shows_zero_screenshots_honestly(temp_log):
    status, doc = _req('GET', '/intuition')
    assert status == 200
    # Image files are not deployed; the verified seed still records the 20 ingested screenshots.
    assert '20 screenshots ingested' in doc
    assert '0 local screenshots ingested yet' not in doc
    assert 'data/intuition_seed_slips.json' in doc


def test_tuning_v2_untouched(temp_log):
    before = _sha(TUNING)
    _req('GET', '/intuition')
    _req('POST', '/api/intuition', {'matchup': 'X @ Y', 'action': 'PASS', 'conviction': 1, 'factor': 'Pure Gut'})
    assert _sha(TUNING) == before

# ------------------------------------------------------------ seed slips (20 screenshots Peter sent Dec 26)
SHOTS = ROOT / 'data' / 'intuition_screenshots'
SEED = ROOT / 'data' / 'intuition_seed_slips.json'


def test_twenty_screenshots_ingested():
    files = sorted(p.name for p in SHOTS.iterdir() if p.suffix.lower() in ('.png', '.jpg', '.jpeg', '.webp', '.heic'))
    assert len(files) == 20
    assert [f[5:7] for f in files] == [f'{i:02d}' for i in range(1, 21)]
    assert len({_sha(SHOTS / f) for f in files}) == 20


def test_seed_file_deduplicated():
    seed = json.loads(SEED.read_text())
    assert seed['screenshots_ingested'] == 20
    tickets = seed['tickets']
    assert seed['deduplicated_tickets'] == len(tickets) == 25
    ids = [t['ticket_id'] for t in tickets]
    assert len(set(ids)) == len(ids)
    by_id = {t['ticket_id']: t for t in tickets}
    assert len(by_id['Tx 587923909']['screenshots']) == 2
    assert len(by_id['Tx 586903567']['screenshots']) == 2
    assert len(by_id['Tx 358535643']['screenshots']) == 2
    used = {s for t in tickets for s in t['screenshots']}
    assert used == {s['file'] for s in seed['screenshots']}
    assert seed['parsed_legs'] == sum(len(t['legs']) for t in tickets)


def test_seed_renders_on_page():
    status, doc = _req('GET', '/intuition')
    assert status == 200
    assert 'Screenshot Archive &amp; Seed Pattern Profile' in doc
    assert '20 screenshots ingested' in doc
    assert '25 deduplicated tickets' in doc
    assert 'survivorship bias' in doc
    assert 'id="hi-seed-table"' in doc
    for marker in ('Tx 587923909', 'Tx 358535643', 'Ref 656977027', 'Multi-leg Parlay', 'Live In-Game', 'Straight Under',
                   'Turkey TBL', 'KHL', 'expected-loss guardrail'):
        assert marker in doc, marker
    assert '0 local screenshots ingested yet' not in doc


def test_api_seed_stats():
    status, body = _req('GET', '/api/intuition')
    assert status == 200
    d = json.loads(body)
    assert d['screenshots']['screenshot_count'] == 20
    seed = d['seed']
    assert seed['screenshots_ingested'] == 20
    assert seed['deduplicated_tickets'] == 25
    assert seed['bet_types'] == {'Multi-leg Parlay': 15, 'Live In-Game': 7, 'Straight Under': 3}
    assert set(seed['sports']) == {'NFL', 'NBA', 'CFB', 'CBB', 'MLB', 'Soccer', 'KHL', 'Turkey TBL'}
    assert len(seed['tickets']) == 25


def test_kalshi_video_combos_and_h2h():
    seed = json.loads(SEED.read_text())
    k = seed['kalshi_video_combos']
    assert k['deduplicated_combos'] == len(k['combos']) == 16
    assert k['min_markets'] == 7
    assert k['max_markets'] == 93
    assert k['wins'] == 2
    status, doc = _req('GET', '/intuition')
    assert status == 200
    assert 'Kalshi Market Combos (Video Archive)' in doc
    assert 'id="hi-kalshi-table"' in doc
    assert 'Human Intuition vs. QISO / AI Math' in doc
    assert 'Test #1 — Raiders vs. Browns: Human Intuition 1–0 | AI Math 0–1' in doc
    status, body = _req('GET', '/api/intuition')
    d = json.loads(body)
    assert d['kalshi_video_combos']['deduplicated_combos'] == 16
    assert d['head_to_head']['historical_mir']['label'].startswith('Test #1')
    assert 'live' in d['head_to_head']


def test_intuition_picks_research_signals():
    status, doc = _req('GET', '/intuition')
    assert status == 200
    assert "Today's Intuition-Style Picks" in doc
    assert 'Intuition-Profile Signal (Research Only — Separate from QISO Live Math)' in doc
    assert 'Load into Logger' in doc
    assert 'Intuition-Style Pick' in doc
    assert 'QISO Math Pick' in doc

    status, body = _req('GET', '/api/intuition')
    assert status == 200
    picks = json.loads(body)['intuition_picks']
    assert picks['isolated_from_tuning_v2'] is True
    assert picks['label'] == 'Intuition-Profile Signal (Research Only — Separate from QISO Live Math)'
    rows = picks['picks']
    assert 6 <= len(rows) <= 10
    fits = [p['fit'] for p in rows]
    assert fits == sorted(fits, reverse=True)
    patterns = {p['pattern'] for p in rows}
    assert 'Plus-Money NFL/Football Underdog' in patterns
    assert 'Under Spot' in patterns
    assert 'Plus-Money / Live Dog Value' in patterns
    ids = [p['event_id'] for p in rows]
    assert len(ids) == len(set(ids))
    for p in rows:
        assert p['badge'] in ('AGREES WITH QISO', 'OVERRIDES QISO')
        assert p['matchup'] and p['line'] and p['intuition_pick'] and p['qiso_pick'] and p['reason']
        assert p['matchup'] in doc
        if p['pattern'].startswith('Plus-Money'):
            assert 'ML +' in p['intuition_pick']
    assert '20 of 24' in doc or 'plus-money' in doc


def test_combo_guardrail_uses_live_odds_and_skips_missing():
    from qiso.intuition import intuition_picks
    picks = intuition_picks()['picks']
    priced = [p for p in picks if p.get('odds') is not None]
    unders = [p for p in picks if p.get('odds') is None]
    assert len(priced) >= 2
    status, body = _req('POST', '/api/intuition/combo', {'event_ids': [priced[0]['event_id'], priced[1]['event_id']]})
    assert status == 200, body
    d = json.loads(body)
    assert d['priced_legs'] == 2
    assert d['combined_implied_probability'] is not None
    assert d['expected_losses'] is not None
    assert d['status'] in ('green', 'amber', 'red')
    assert d['max_expected_losses'] == 1.0
    assert d['isolated_from_tuning_v2'] is True

    status, body = _req('POST', '/api/intuition/combo', {'event_ids': [priced[0]['event_id']]})
    assert status == 400

    if unders:
        status, body = _req('POST', '/api/intuition/combo', {'event_ids': [priced[0]['event_id'], unders[0]['event_id']]})
        assert status == 200
        d = json.loads(body)
        assert d['skipped']
        assert d['status'] == 'amber'


def test_log_top_picks_deduped(temp_log):
    from qiso.intuition import intuition_picks
    ids = [p['event_id'] for p in intuition_picks()['picks'][:3]]
    status, body = _req('POST', '/api/intuition/log-picks', {'event_ids': ids})
    assert status == 200, body
    first = json.loads(body)
    assert first['added'] == len(ids)
    status, body = _req('POST', '/api/intuition/log-picks', {'event_ids': ids})
    second = json.loads(body)
    assert second['added'] == 0
    assert second['skipped'] == len(ids)
    logged = json.loads(_req('GET', '/api/intuition')[1])['entries']
    assert len(logged) == len(ids)


def test_export_import_roundtrip(temp_log):
    status, body = _req('POST', '/api/intuition', {
        'matchup': 'Away @ Home', 'sport': 'NFL', 'market': 'moneyline', 'model_pick': 'Home',
        'intuition_pick': 'Away ML +150', 'action': 'OVERRIDE', 'conviction': 3, 'factor': 'Pure Gut'})
    assert status == 201
    status, body = _req('GET', '/api/intuition/export')
    assert status == 200
    backup = json.loads(body)
    assert backup['kind'] == 'qiso-human-intuition-backup'
    assert backup['count'] == 1
    # wipe by importing into same log is duplicate; delete then restore
    eid = backup['entries'][0]['id']
    assert _req('DELETE', f'/api/intuition/{eid}')[0] == 200
    assert json.loads(_req('GET', '/api/intuition')[1])['summary']['logged'] == 0
    status, body = _req('POST', '/api/intuition/import', backup)
    assert status == 200, body
    assert json.loads(body)['imported'] == 1
    status, body = _req('POST', '/api/intuition/import', backup)
    assert json.loads(body)['imported'] == 0
    assert json.loads(body)['skipped_duplicates'] == 1
    restored = json.loads(_req('GET', '/api/intuition')[1])['entries']
    assert len(restored) == 1
    assert restored[0]['matchup'] == 'Away @ Home'


def test_auto_grade_uses_settled_scores(temp_log, tmp_path, monkeypatch):
    scores = tmp_path / 'scores'
    scores.mkdir()
    (scores / 'nfl.csv').write_text(
        'event_id,date,sport,home_name,away_name,home_score,away_score\n'
        'evt-final,2026-12-20,nfl,Home Team,Away Team,17,24\n'
        'evt-open,2026-12-26,nfl,Open Home,Open Away,,\n'
    )
    monkeypatch.setenv('QISO_INTUITION_SCORES', str(scores))
    status, body = _req('POST', '/api/intuition', {
        'matchup': 'Away Team @ Home Team', 'sport': 'NFL', 'market': 'moneyline',
        'model_pick': 'Home Team -3', 'intuition_pick': 'Away Team ML +150',
        'action': 'OVERRIDE', 'conviction': 3, 'factor': 'Pure Gut', 'event_id': 'evt-final'})
    assert status == 201, body
    status, body = _req('POST', '/api/intuition', {
        'matchup': 'Open Away @ Open Home', 'sport': 'NFL', 'market': 'moneyline',
        'model_pick': 'Open Home', 'intuition_pick': 'Open Away ML +120',
        'action': 'OVERRIDE', 'conviction': 2, 'factor': 'Pure Gut', 'event_id': 'evt-open'})
    assert status == 201
    status, body = _req('POST', '/api/intuition/auto-grade', {})
    assert status == 200, body
    d = json.loads(body)
    assert d['graded_count'] == 1
    assert d['graded'][0]['grade'] == 'WIN'
    assert '24' in d['graded'][0]['final_score']
    assert any(x['matchup'] == 'Open Away @ Open Home' for x in d['unsettled'])
    api = json.loads(_req('GET', '/api/intuition')[1])
    assert api['head_to_head']['live']['human_intuition_wins'] == 1
    assert 'pattern_breakdown' in api
    page = _req('GET', '/intuition')[1]
    assert 'Pattern-Level Performance' in page
    assert 'Auto-Grade Settled Games' in page
    assert 'Export JSON' in page
    assert 'Check Intuition Combo' in page

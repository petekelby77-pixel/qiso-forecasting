"""Tests for the QISO talking bet log (fact-only rule feedback)."""
import json
import sqlite3
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from qiso import bet_log as bl


PACKERS = dict(entry_id='t1', date='2026-12-13', game='Packers at Broncos', sport='NFL', pick='Packers',
               pick_type='spread', locked_line=-5.5, closing_line=-11, result='win')
LATE_LEG = dict(entry_id='t2', date='2026-12-14', game='Raiders at Falcons', sport='NFL', pick='Raiders',
                added_leg=True, minutes_before_start=30, result='loss')


def test_spoken_numbers():
    assert bl.spoken_spread(-5.5) == 'minus five and a half'
    assert bl.spoken_spread(-11) == 'minus eleven'
    assert bl.spoken_spread(3) == 'plus three'
    assert bl.spoken_minutes(30) == 'thirty minutes'
    assert bl.spoken_minutes(1) == 'one minute'
    assert bl.spoken_percent(0.02) == 'two percent'
    assert bl.spoken_percent(0.015) == 'one and a half percent'
    assert bl.number_to_words(105) == 'one hundred five'


def test_example_sentences_exact():
    assert bl.evaluate_settled_bet(PACKERS)['sentence'] == (
        'You locked the Packers at minus five and a half before the line moved to minus eleven, rule followed.')
    assert bl.evaluate_settled_bet(LATE_LEG)['sentence'] == (
        'You added a leg thirty minutes before kickoff, rule broken.')
    assert bl.evaluate_settled_bet(dict(pick='Chiefs', sport='NFL', pick_type='moneyline', stake=30,
                                        bankroll=1000, odds=-150))['sentence'] == (
        'You kept your stake inside the bankroll cap on the Chiefs moneyline, rule followed.')
    assert bl.evaluate_settled_bet(dict(pick='Arsenal', sport='soccer', game='Arsenal at Chelsea'))['sentence'] == (
        'You played a quarantined soccer match against the paper-only rule, rule broken.')
    assert bl.evaluate_settled_bet(dict(pick='Bulls', sport='NBA', pick_type='total', edge=0.012,
                                        action='skip'))['sentence'] == (
        'You skipped the coin-flip edge under two percent on the Bulls total, rule followed.')


def test_broken_rule_dimensions():
    e = bl.evaluate_settled_bet(dict(pick='Bulls', sport='NBA', pick_type='total', edge=0.01))
    assert e['rule_status'] == 'broken' and e['rule_category'] == 'edge_floor'
    e = bl.evaluate_settled_bet(dict(pick='Bears', sport='NFL', stake_pct=0.08))
    assert e['rule_status'] == 'broken' and 'over the five percent bankroll cap' in e['sentence']
    e = bl.evaluate_settled_bet(dict(pick='Ravens', sport='NFL', pick_type='moneyline', odds=-600, stake_pct=0.03))
    assert e['rule_status'] == 'broken' and 'one and a half percent heavy-favorite cap' in e['sentence']
    e = bl.evaluate_settled_bet(dict(pick='Duke', sport='CBB', model_prob=0.61, league_threshold=0.70))
    assert e['rule_status'] == 'broken' and 'speak-up threshold' in e['sentence']
    e = bl.evaluate_settled_bet(dict(pick='Bills', sport='NFL', pick_type='spread', locked_line=-7,
                                     closing_line=-3, chased_line=True))
    assert e['rule_status'] == 'broken' and e['rule_category'] == 'early_lock'
    # late leg via timestamps, basketball uses tipoff
    e = bl.evaluate_settled_bet(dict(pick='Lakers', sport='NBA', added_leg=True,
                                     added_at='2026-12-14T02:30:00+00:00', start_utc='2026-12-14T03:00:00+00:00'))
    assert e['sentence'] == 'You added a leg thirty minutes before tipoff, rule broken.'


def test_followed_cases_and_sentence_endings():
    e = bl.evaluate_settled_bet(dict(pick='Arsenal', sport='soccer', action='skip'))
    assert e['rule_status'] == 'followed' and 'paper-only' in e['sentence']
    e = bl.evaluate_settled_bet(dict(pick='Iowa', sport='CBB', model_prob=0.80, league_threshold=0.70))
    assert e['rule_status'] == 'followed'
    e = bl.evaluate_settled_bet(dict(pick='Ravens', sport='NFL', odds=-600, stake_pct=0.01))
    assert e['sentence'] == 'You kept your stake inside the heavy-favorite cap on the Ravens, rule followed.'
    for rec in (PACKERS, LATE_LEG, dict(pick='X', edge=0.05), dict(pick='Y')):
        s = bl.evaluate_settled_bet(rec)['sentence']
        assert s.endswith(('rule followed.', 'rule broken.', 'no rule data recorded.'))
        for bad in ('should', 'mistake', 'unfortunately', 'bad', 'wrong'):
            assert bad not in s.lower()


def test_broken_rule_wins_when_multiple_apply():
    rec = dict(PACKERS, stake_pct=0.09)
    e = bl.evaluate_settled_bet(rec)
    assert e['rule_status'] == 'broken' and e['rule_category'] == 'stake_cap'
    assert len(e['rules_checked']) == 2


def test_entry_fields():
    e = bl.evaluate_settled_bet(PACKERS)
    for k in ('entry_id', 'date', 'game', 'sport', 'pick', 'result', 'rule_status', 'rule_category', 'sentence', 'created_at'):
        assert k in e
    assert e['date'] == '2026-12-13' and e['result'] == 'win' and e['sport'] == 'NFL'


def test_persistence_idempotency_and_filters(tmp_path):
    log = tmp_path / 'bet_log_feedback.jsonl'
    a = bl.record_settled_bet(PACKERS, log)
    b = bl.record_settled_bet(LATE_LEG, log)
    c = bl.record_settled_bet(dict(PACKERS), log)  # duplicate entry_id
    assert a['appended'] and b['appended'] and not c['appended']
    assert len(log.read_text().strip().splitlines()) == 2
    bl.record_settled_bet(dict(entry_id='t3', date='2026-12-15', pick='Chiefs', sport='NFL',
                               pick_type='moneyline', stake_pct=0.02, result='win'), log)
    allt = bl.read_bet_log(limit=10, log_path=log)
    assert allt['count'] == 3 and allt['followed'] == 2 and allt['broken'] == 1
    assert [e['entry_id'] for e in allt['entries']] == ['t1', 't2', 't3']
    assert allt['spoken_summary'].startswith('Here are your last three bet log entries')
    broken = bl.read_bet_log(rule_status='broken', log_path=log)
    assert broken['count'] == 1 and broken['entries'][0]['entry_id'] == 't2'
    assert 'rule broken.' in broken['spoken_summary'] and 'rule followed.' not in broken['spoken_summary']
    d = bl.read_bet_log(date='2026-12-15', log_path=log)
    assert d['count'] == 1 and d['entries'][0]['entry_id'] == 't3'
    assert bl.read_bet_log(limit=1, log_path=log)['entries'][0]['entry_id'] == 't3'
    assert bl.read_bet_log(log_path=tmp_path / 'missing.jsonl')['spoken_summary'] == 'Your bet log is empty so far.'
    for line in log.read_text().splitlines():
        json.loads(line)


def test_voice_commands(tmp_path, monkeypatch):
    log = tmp_path / 'bet_log_feedback.jsonl'
    bl.record_settled_bet(PACKERS, log)
    bl.record_settled_bet(LATE_LEG, log)
    monkeypatch.setattr(bl, 'DEFAULT_LOG_PATH', log)
    import voice_commands as vc
    r = vc.route_voice_command('read my bet log')
    assert r['intent'] == 'bet_log'
    assert 'You added a leg thirty minutes before kickoff, rule broken.' in r['spoken_text']
    assert 'You locked the Packers at minus five and a half' in r['spoken_text']
    r = vc.route_voice_command('rules broken')
    assert r['intent'] == 'bet_log'
    assert 'rule broken.' in r['spoken_text'] and 'Packers' not in r['spoken_text']
    r = vc.route_voice_command('did I follow the rules')
    assert 'bet log' in r['spoken_text'].lower() or 'rule' in r['spoken_text'].lower()
    r = vc.route_voice_command('rules followed')
    assert 'rule followed.' in r['spoken_text'] and 'rule broken.' not in r['spoken_text']
    r = vc.route_voice_command('my record')
    assert 'season record' in r['spoken_text'] and 'bet log' in r['spoken_text']
    assert '*' not in r['spoken_text']


def test_api_bet_log(tmp_path, monkeypatch):
    log = tmp_path / 'bet_log_feedback.jsonl'
    monkeypatch.setattr(bl, 'DEFAULT_LOG_PATH', log)
    from web_service import Handler
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True); t.start()
    base = f'http://127.0.0.1:{server.server_port}'
    try:
        for rec in (PACKERS, LATE_LEG):
            req = urllib.request.Request(base + '/api/bet-log/record', data=json.dumps(rec).encode(),
                                         headers={'Content-Type': 'application/json'}, method='POST')
            with urllib.request.urlopen(req) as resp:
                out = json.load(resp)
                assert out['appended'] is True and out['sentence'].endswith(('rule followed.', 'rule broken.'))
        with urllib.request.urlopen(base + '/api/bet-log') as resp:
            d = json.load(resp)
            assert d['count'] == 2 and 'spoken_summary' in d
        with urllib.request.urlopen(base + '/api/bet-log?status=broken&limit=5') as resp:
            d = json.load(resp)
            assert d['count'] == 1 and d['entries'][0]['rule_status'] == 'broken'
        with urllib.request.urlopen(base + '/api/bet-log?date=2026-12-13') as resp:
            d = json.load(resp)
            assert d['count'] == 1 and d['entries'][0]['entry_id'] == 't1'
        with urllib.request.urlopen(base + '/api/voice?q=bet+log') as resp:
            assert json.load(resp)['intent'] == 'bet_log'
    finally:
        server.shutdown(); server.server_close(); t.join()


def test_backfill_from_ledger(tmp_path):
    db = tmp_path / 'prospective.db'
    con = sqlite3.connect(db)
    con.execute('CREATE TABLE forecasts(sport TEXT,event TEXT,version TEXT,generated TEXT,start TEXT,p TEXT,baseline TEXT)')
    con.execute('CREATE TABLE settlements(sport TEXT,event TEXT,settled TEXT,outcome INTEGER)')
    con.execute("INSERT INTO forecasts VALUES ('NFL','1','v','2026-12-13T10:00:00+00:00','2026-12-13T18:00:00+00:00','[0.6,0,0.4]','[0.5,0,0.5]')")
    con.execute("INSERT INTO forecasts VALUES ('soccer','2','v','2026-12-13T10:00:00+00:00','2026-12-13T18:00:00+00:00','[0.6,0.2,0.2]','[0.5,0.2,0.3]')")
    con.execute("INSERT INTO forecasts VALUES ('NBA','3','v','2026-12-13T20:00:00+00:00','2026-12-13T18:00:00+00:00','[0.4,0,0.6]','[0.5,0,0.5]')")
    con.execute("INSERT INTO settlements VALUES ('NFL','1','x',0)")
    con.execute("INSERT INTO settlements VALUES ('soccer','2','x',1)")
    con.execute("INSERT INTO settlements VALUES ('NBA','3','x',2)")
    con.commit(); con.close()
    log = tmp_path / 'bl.jsonl'
    r = bl.backfill_from_ledger(db, log_path=log)
    assert r['generated'] == 3 and r['appended'] == 3
    by_id = {e['entry_id']: e for e in r['entries']}
    assert by_id['ledger:NFL:1']['sentence'].endswith('before kickoff, rule followed.')
    assert by_id['ledger:NFL:1']['result'] == 'win'
    assert 'paper-only' in by_id['ledger:soccer:2']['sentence']
    assert by_id['ledger:soccer:2']['result'] == 'loss'
    assert by_id['ledger:NBA:3']['sentence'].endswith('after tipoff, rule broken.')
    assert all(e['sentence'].startswith('The system') for e in r['entries'])
    assert bl.backfill_from_ledger(db, log_path=log)['appended'] == 0
    assert bl.backfill_from_ledger(tmp_path / 'nope.db', log_path=log)['available'] is False

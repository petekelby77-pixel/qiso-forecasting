import copy
import csv
import json
from datetime import datetime, timezone

from qiso import sharp_tracker as s


def write(root, name, data):
    p = root / name
    p.parent.mkdir(parents=True, exist_ok=True)
    if name.endswith('.csv'):
        with p.open('w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(data[0]))
            w.writeheader()
            w.writerows(data)
    else:
        p.write_text(json.dumps(data))


def fixture(root):
    write(root, 'data/opening_line_snapshots.json', {'games': {'nba:1': {
        'sport': 'nba', 'event_id': '1', 'away_name': 'Chicago Bulls', 'home_name': 'Atlanta Hawks',
        'start_utc': '2026-12-30T00:00:00Z', 'first_seen_utc': '2026-12-28T12:00:00Z',
        'opener_market_spread': -3.0, 'opener_market_total': 220.0,
        'opener_ml_home': -150, 'opener_ml_away': 130, 'snapshots': []}}})
    pick = dict(sport='nba', event_id='1', away='Chicago Bulls', home='Atlanta Hawks',
                start_pt='2026-12-29 16:00 PST', game_state='pre',
                market_observed_utc='2026-12-29T15:00:00Z', market_home_spread='-4',
                market_total='222', market_ml_home='-170', market_ml_away='150',
                pick='Atlanta Hawks', pick_prob='.68', p_home='.68',
                model_home_spread='-6', model_total='219', over_under_pick='Under',
                edge_gate_passed='True')
    write(root, 'reports/daily/picks/picks-2026-12-29.csv', [pick])
    split = {'fetched_at_utc': '2026-12-29T15:01:00Z', 'status': {'nba': 'ok'}, 'games': [{
        'sport': 'nba', 'source_event': 'nba/9', 'away': 'Bulls', 'home': 'Hawks',
        'start_utc': '2026-12-30T00:00:00Z', 'markets': {
            'spread': dict(available=True, side_a='CHI (+4)', side_b='ATL (-4)',
                           tickets_a=60, tickets_b=40, money_a=40, money_b=60),
            'total': dict(available=True, side_a='Over (o222)', side_b='Under (u222)',
                          tickets_a=30, tickets_b=70, money_a=30, money_b=70),
            'moneyline': dict(available=True, side_a='CHI', side_b='ATL',
                              tickets_a=30, tickets_b=70, money_a=50, money_b=50)}}]}
    write(root, 'data/public_splits.json', {'live_splits': split})
    return split


def test_capture_dedupe_and_grade(tmp_path):
    split = fixture(tmp_path)
    t = s.ts('2026-12-29T15:05:00Z')
    out = s.run(root=tmp_path, now=t)
    assert out['added'] == 3
    log = s.read_log(tmp_path)['signals']
    spread = log['nba:1|spread|home']
    assert spread['signal_type'] == 'both'
    assert spread['line']['line'] == -4
    assert spread['opener']['line'] == -3
    assert spread['qiso_agrees'] is True
    total = log['nba:1|total|over']
    assert total['signal_type'] == 'rlm'
    assert total['qiso_agrees'] is False
    ml = log['nba:1|moneyline|away']
    assert ml['signal_type'] == 'gap'
    assert ml['line']['line'] == 150

    write(tmp_path, 'data/clv_line_log.json', {'picks': {'2026-12-29:NBA:1': {
        'sport': 'NBA', 'event_id': '1', 'away': 'Chicago Bulls', 'home': 'Atlanta Hawks',
        'start_pt': '2026-12-29 16:00 PST', 'pick': 'Atlanta Hawks',
        'closing_home_spread': -5, 'closing_total': 221, 'closing_novig': .65,
        'closing_utc': '2026-12-29T23:50:00Z'}}})
    write(tmp_path, 'data/live/market_latest.csv', [dict(
        sport='nba', event_id='1', provider='espn:draftkings',
        observed_utc='2026-12-30T00:30:00Z', start_utc='2026-12-30T00:00:00Z',
        ml_home=-900, ml_away=600, spread_home=-20, total=250)])
    write(tmp_path, 'data/live/live_status.json', {'games': [dict(
        sport='nba', event_id='1', start_utc='2026-12-30T00:00:00Z', state='post',
        status='STATUS_FINAL', completed=True, home_name='Atlanta Hawks', away_name='Chicago Bulls',
        home_score=113, away_score=109)]})
    out = s.run(root=tmp_path, now=s.ts('2026-12-30T03:00:00Z'))
    assert out['graded'] == 3
    log = s.read_log(tmp_path)['signals']
    assert log['nba:1|spread|home']['result'] == 'push'
    assert log['nba:1|spread|home']['line']['line'] == -4
    assert log['nba:1|spread|home']['clv']['status'] == 'beat'
    assert log['nba:1|spread|home']['clv']['value'] == 1
    assert log['nba:1|total|over']['result'] == 'push'
    assert log['nba:1|total|over']['clv']['status'] == 'worse'
    assert log['nba:1|moneyline|away']['result'] == 'loss'

    before = copy.deepcopy(log)
    s.run(root=tmp_path, now=s.ts('2026-12-29T16:00:00Z'))
    assert len(s.read_log(tmp_path)['signals']) == 3
    assert s.read_log(tmp_path)['signals']['nba:1|spread|home']['result'] == before['nba:1|spread|home']['result']


def test_no_new_signals_after_start_or_stale(tmp_path):
    fixture(tmp_path)
    assert s.run(root=tmp_path, now=s.ts('2026-12-30T00:01:00Z'))['added'] == 0
    fixture(tmp_path)
    assert s.run(root=tmp_path, now=s.ts('2026-12-29T23:00:00Z'),
                 splits={'fetched_at_utc': '2026-12-28T10:00:00Z', 'games': []})['added'] == 0


def test_thresholds_and_directions():
    vals = {'away': {'gap': 0, 'tickets': 70}, 'home': {'gap': 0, 'tickets': 30}}
    lines = {'away': {'line': 3.5}, 'home': {'line': -3.5}}
    opens = {'away': {'line': 3}, 'home': {'line': -3}}
    assert s.detect('spread', vals, lines, opens) == {'home': ['rlm']}
    lines['home']['line'] = -3.25
    assert s.detect('spread', vals, lines, opens) == {}
    vals = {'over': {'gap': 14, 'tickets': 60}, 'under': {'gap': 15, 'tickets': 40}}
    assert s.detect('total', vals, {'over': {'line': 219}, 'under': {'line': 219}},
                    {'over': {'line': 220}, 'under': {'line': 220}}) == {'under': ['gap', 'rlm']}


def test_page_renders(tmp_path):
    from qiso.sharp_tracker_page import render
    fixture(tmp_path)
    t = s.ts('2026-12-29T15:05:00Z')
    s.run(root=tmp_path, now=t)
    doc = render(tmp_path, t)
    assert 'Sharp Money Tracker' in doc
    assert 'Atlanta Hawks -4' in doc
    assert '52.4%' in doc
    assert 'QISO disagrees' in doc

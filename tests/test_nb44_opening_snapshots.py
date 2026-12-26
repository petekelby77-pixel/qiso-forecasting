"""NB-44: multi-day opening-line snapshots — immutable openers, move calc, /opening-lines rendering."""
from __future__ import annotations

import json

from qiso import opening_lines, opening_snapshots as OS


def _game(spread, total=45.5, obs='2026-12-26T16:00:00+00:00', sport='cfb', eid='1'):
    return {
        'sport': sport, 'event_id': eid, 'start_utc': '2026-12-30T20:00Z',
        'home_name': 'Home U', 'away_name': 'Away St', 'observed_utc': obs, 'provider': 'espn:draftkings',
        'market_spread': spread, 'market_total': total, 'ml_home': -150, 'ml_away': 130,
    }


def test_opener_fields_are_never_overwritten():
    data = {'games': {}}
    OS.merge_observations(data, {'cfb:1': _game(3.0)}, {'cfb:1': {'qiso_spread': 6.0, 'qiso_p_home': 0.3}}, 't0')
    rec = data['games']['cfb:1']
    locked = {f: rec[f] for f in OS.OPENER_FIELDS}
    assert locked['opener_market_spread'] == 3.0
    assert locked['opener_qiso_spread'] == 6.0
    assert locked['first_seen_utc'] == '2026-12-26T16:00:00+00:00'

    OS.merge_observations(
        data, {'cfb:1': _game(6.5, total=47.0, obs='2026-12-28T16:00:00+00:00')},
        {'cfb:1': {'qiso_spread': 1.0, 'qiso_p_home': 0.5}}, 't1')
    rec = data['games']['cfb:1']
    assert {f: rec[f] for f in OS.OPENER_FIELDS} == locked
    assert rec['latest_market_spread'] == 6.5
    assert rec['latest_qiso_spread'] == 1.0
    assert rec['latest_seen_utc'] == '2026-12-28T16:00:00+00:00'
    assert len(rec['snapshots']) == 2
    assert rec['snapshots'][0]['market_spread'] == 3.0


def test_missing_model_at_first_sighting_is_marked_and_not_backfilled():
    data = {'games': {}}
    OS.merge_observations(data, {'cfb:1': _game(3.0)}, {}, 't0')
    rec = data['games']['cfb:1']
    assert rec['opener_qiso_spread'] is None
    assert rec['opener_qiso_status'] == 'unavailable at first sighting'
    OS.merge_observations(data, {'cfb:1': _game(5.0, obs='2026-12-27T16:00:00+00:00')},
                          {'cfb:1': {'qiso_spread': 7.0, 'qiso_p_home': 0.3}}, 't1')
    assert rec['opener_qiso_spread'] is None
    assert rec['latest_qiso_spread'] == 7.0


def test_games_without_market_line_are_not_recorded():
    data = {'games': {}}
    g = _game(None, total=None)
    g['ml_home'] = g['ml_away'] = None
    stats = OS.merge_observations(data, {'cfb:1': g}, {}, 't0')
    assert data['games'] == {}
    assert stats['no_market_yet'] == 1


def test_move_and_predicted_move():
    data = {'games': {}}
    # Opener home +3.0; QISO opener home +6.0 => QISO liked the away side more than the market.
    OS.merge_observations(data, {'cfb:1': _game(3.0)}, {'cfb:1': {'qiso_spread': 6.0, 'qiso_p_home': 0.3}}, 't0')
    rec = data['games']['cfb:1']
    assert rec['market_move_pts'] == 0.0
    assert rec['predicted_move'] == OS.PENDING

    # Small move under 0.5 stays pending.
    OS.merge_observations(data, {'cfb:1': _game(3.0, obs='2026-12-26T18:00:00+00:00')}, {}, 't1')
    assert rec['predicted_move'] == OS.PENDING

    # Market moves to home +6.5: toward the away side, same side QISO leaned.
    OS.merge_observations(data, {'cfb:1': _game(6.5, obs='2026-12-28T16:00:00+00:00')}, {}, 't2')
    assert rec['market_move_pts'] == 3.5
    assert rec['predicted_move'].startswith('Yes')
    assert 'Away St' in rec['predicted_move']

    # Market moves back to home +1.0: toward the home side, opposite QISO's opener lean.
    OS.merge_observations(data, {'cfb:1': _game(1.0, obs='2026-12-29T16:00:00+00:00')}, {}, 't3')
    assert rec['market_move_pts'] == -2.0
    assert rec['predicted_move'].startswith('No')
    assert rec['opener_market_spread'] == 3.0


def test_snapshot_history_is_bounded_and_keeps_opener():
    data = {'games': {}}
    for i in range(OS.MAX_SNAPSHOTS + 10):
        OS.merge_observations(data, {'cfb:1': _game(3.0 + i * 0.5, obs=f'2026-12-26T{i % 24:02d}:00:00+00:00')}, {}, 't')
    snaps = data['games']['cfb:1']['snapshots']
    assert len(snaps) <= OS.MAX_SNAPSHOTS
    assert snaps[0]['market_spread'] == 3.0


def test_opening_lines_page_renders_snapshots(tmp_path, monkeypatch):
    path = tmp_path / 'snap.json'
    data = {'games': {}, 'updated_utc': '2026-12-26T16:37:03+00:00', 'lookahead_days_by_sport': OS.LOOKAHEAD_DAYS}
    OS.merge_observations(data, {'cfb:1': _game(3.0)}, {'cfb:1': {'qiso_spread': 6.0, 'qiso_p_home': 0.3}}, 't0')
    OS.merge_observations(data, {'cfb:1': _game(6.5, obs='2026-12-28T16:00:00+00:00')}, {}, 't1')
    path.write_text(json.dumps(data))
    monkeypatch.setattr(OS, 'SNAPSHOT_PATH', path)
    doc = opening_lines.render_opening_lines_page()
    assert 'id="qiso-opening-snapshots"' in doc
    assert 'id="qiso-opening-snapshots-table"' in doc
    assert 'Away St @ Home U' in doc
    assert 'Yes — market moved toward Away St' in doc
    # Existing Week 15 report content is preserved.
    assert 'id="opening-lines-table"' in doc
    assert 'Seattle Seahawks @ Philadelphia Eagles' in doc
    assert 'id="teddy-commentary"' in doc

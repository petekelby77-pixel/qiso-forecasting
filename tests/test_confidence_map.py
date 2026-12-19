"""Tests for the QISO league-by-league confidence map."""
import json
import sqlite3
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from qiso import confidence_map as cm

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / 'data' / 'ledger' / 'prospective.db'


@pytest.fixture(scope='module')
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp('cmap') / 'confidence_map.json'
    return cm.build_confidence_map_from_ledger(LEDGER, out, daily_dir=Path('/nonexistent'))


def _expected_from_ledger():
    c = sqlite3.connect(f'file:{LEDGER}?mode=ro', uri=True)
    rows = c.execute('SELECT f.sport, f.p, s.outcome FROM forecasts f '
                     'JOIN settlements s ON f.sport = s.sport AND f.event = s.event').fetchall()
    c.close()
    exp = {}
    for sport, p, o in rows:
        lg = cm.normalize_league(sport)
        p = json.loads(p)
        i = 0 if p[0] >= p[-1] else len(p) - 1
        w, n = exp.get(lg, (0, 0))
        exp[lg] = (w + int(i == o), n + 1)
    return exp


def test_empirical_recomputation_matches_ledger(built):
    exp = _expected_from_ledger()
    for lg in cm.LEAGUES:
        e = built['leagues'][lg]
        w, n = exp[lg]
        assert e['settled_wins'] == w
        assert e['settled_losses'] == n - w
        assert e['settled_n'] == n
        assert e['empirical_win_rate'] == pytest.approx(round(w / n, 4))
        for k in ('tier', 'min_edge_pct', 'max_daily_picks', 'max_daily_alerts',
                  'stake_multiplier', 'plain_english_rule'):
            assert k in e
    # Known headline numbers from the settled prospective record.
    assert (built['leagues']['CBB']['settled_wins'], built['leagues']['CBB']['settled_n']) == (690, 906)
    assert (built['leagues']['SOCCER']['settled_wins'], built['leagues']['SOCCER']['settled_n']) == (15, 38)


def test_build_persists_config(tmp_path):
    out = tmp_path / 'm.json'
    m = cm.build_confidence_map_from_ledger(LEDGER, out)
    assert out.exists()
    assert json.loads(out.read_text())['leagues'].keys() == m['leagues'].keys()
    loaded = cm.load_confidence_map(out)
    assert loaded['leagues']['NHL']['settled_n'] == m['leagues']['NHL']['settled_n']


def test_tiny_synthetic_ledger(tmp_path):
    db = tmp_path / 'tiny.db'
    c = sqlite3.connect(db)
    c.execute('CREATE TABLE forecasts(sport TEXT,event TEXT,version TEXT,generated TEXT,start TEXT,p TEXT,baseline TEXT)')
    c.execute('CREATE TABLE settlements(sport TEXT,event TEXT,settled TEXT,outcome INTEGER)')
    for i, (p, o) in enumerate([([0.7, 0, 0.3], 0), ([0.2, 0, 0.8], 0), ([0.6, 0, 0.4], 0)]):
        c.execute('INSERT INTO forecasts VALUES (?,?,?,?,?,?,?)', ('NHL', str(i), 'v', '', '', json.dumps(p), None))
        c.execute('INSERT INTO settlements VALUES (?,?,?,?)', ('NHL', str(i), '', o))
    c.commit()
    c.close()
    m = cm.build_confidence_map_from_ledger(db, tmp_path / 'o.json', daily_dir=tmp_path)
    assert m['leagues']['NHL']['settled_wins'] == 2
    assert m['leagues']['NHL']['settled_losses'] == 1
    assert m['leagues']['NHL']['settled_n'] == 3


@pytest.mark.parametrize('alias,canon', [
    ('EPL', 'SOCCER'), ('epl', 'SOCCER'), ('soccer', 'SOCCER'), ('Premier League', 'SOCCER'),
    ('NCAAB', 'CBB'), ('cbb', 'CBB'), ('NCAAF', 'CFB'), ('cfb', 'CFB'),
    ('nfl', 'NFL'), ('NBA', 'NBA'), ('nhl', 'NHL'),
])
def test_alias_normalization(alias, canon):
    assert cm.normalize_league(alias) == canon
    assert cm.get_league_policy(alias)['league'] == canon


def test_cbb_aggressive_vs_soccer_quiet(built):
    cbb = cm.get_league_policy('NCAAB', built)
    soc = cm.get_league_policy('EPL', built)
    assert cbb['tier'] == 'aggressive' and cbb['max_daily_alerts'] > 0 and cbb['stake_multiplier'] > 0
    assert soc['tier'] == 'quiet' and soc['paper_only'] is True
    assert soc['max_daily_alerts'] == 0 and soc['max_daily_picks'] == 0 and soc['stake_multiplier'] == 0.0
    assert soc['soccer_policy_status'] == 'quarantined_paper_only'
    ok, _ = cm.should_surface_pick({'league': 'CBB', 'model_prob': 0.62}, built)
    assert ok
    ok, reason = cm.should_surface_pick({'sport': 'soccer', 'model_prob': 0.95}, built)
    assert not ok and 'quiet' in reason
    ok, _ = cm.should_emit_alert({'league': 'EPL'}, {}, built)
    assert not ok
    ok, _ = cm.should_emit_alert({'league': 'NCAAB'}, {}, built)
    assert ok


def test_thresholds_quiet_low_confidence(built):
    nba_thr = built['leagues']['NBA']['min_model_prob']
    ok, reason = cm.should_surface_pick({'league': 'NBA', 'model_prob': nba_thr - 0.05, 'edge_pct': 5}, built)
    assert not ok and 'below' in reason
    # confidence labels are accepted when no probability is given
    ok, _ = cm.should_surface_pick({'league': 'NFL', 'winner_conf': 'High'}, built)
    assert ok
    ok, _ = cm.should_surface_pick({'league': 'NFL', 'winner_conf': 'Low'}, built)
    assert not ok
    # standard league edge gate
    ok, reason = cm.should_surface_pick({'league': 'NFL', 'model_prob': 0.7, 'edge_pct': 0.5}, built)
    assert not ok and 'edge' in reason


def test_pick_caps_per_league(built):
    picks = [{'league': 'CBB', 'game': f'c{i}', 'model_prob': 0.60 + i * 0.01} for i in range(11)]
    picks += [{'league': 'NHL', 'game': f'h{i}', 'model_prob': 0.70, 'edge_pct': 4} for i in range(4)]
    picks += [{'league': 'EPL', 'game': 's1', 'model_prob': 0.9}]
    res = cm.filter_picks_by_confidence_map(picks, built)
    by = {}
    for p in res['surfaced']:
        by[cm.normalize_league(p['league'])] = by.get(cm.normalize_league(p['league']), 0) + 1
    assert by.get('CBB') == built['leagues']['CBB']['max_daily_picks'] == 8
    assert by.get('NHL') == built['leagues']['NHL']['max_daily_picks'] == 2
    assert 'SOCCER' not in by
    assert res['counts']['surfaced'] + res['counts']['quieted'] == len(picks)
    # strongest CBB picks kept
    kept = sorted(p['model_prob'] for p in res['surfaced'] if p['league'] == 'CBB')
    assert kept[0] == pytest.approx(0.63)
    assert any('daily limit' in p['confidence_map_reason'] for p in res['quieted'])


def test_alert_volume_caps(built):
    for lg in ('CBB', 'NHL', 'NFL'):
        cap = built['leagues'][lg]['max_daily_alerts']
        ok, _ = cm.should_emit_alert({'league': lg}, {lg: cap - 1}, built)
        assert ok
        ok, reason = cm.should_emit_alert({'league': lg}, {lg: cap}, built)
        assert not ok and 'already sent' in reason
    # alias keys in the sent counter are counted
    ok, _ = cm.should_emit_alert({'league': 'CBB'}, {'NCAAB': 6}, built)
    assert not ok
    assert built['leagues']['NHL']['max_daily_alerts'] == 1
    assert built['leagues']['SOCCER']['max_daily_alerts'] == 0


def test_cli_prints_plain_english(capsys):
    assert cm.main(['--no-refresh']) == 0
    out = capsys.readouterr().out
    for lg in cm.LEAGUES:
        assert lg in out


def test_api_confidence_map_endpoint():
    import web_service
    srv = ThreadingHTTPServer(('127.0.0.1', 0), web_service.Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{srv.server_port}/api/confidence-map', timeout=10) as r:
            assert r.status == 200
            data = json.loads(r.read())
    finally:
        srv.shutdown()
        srv.server_close()
    assert set(cm.LEAGUES) <= set(data['leagues'])
    assert data['leagues']['CBB']['tier'] == 'aggressive'
    assert data['leagues']['SOCCER']['max_daily_alerts'] == 0

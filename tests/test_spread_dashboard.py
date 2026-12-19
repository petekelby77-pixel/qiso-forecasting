"""Spread rows alongside moneylines on the QISO dashboard (/, /daily, /api/first-screen)."""
import json
import re
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pandas as pd
import pytest

from qiso import spread_display as sd
from live_board import render_live_board
from voice_commands import build_first_screen_data

CAL = {'markets': {'spread': {'sports': {'nhl': {'slope': 0.38}, 'nfl': {'slope': 0.0},
                                        'nba': {'slope': 0.0}, 'cbb': {'slope': 0.0}}}}}


def _row(**kw):
    base = dict(as_of='2026-12-19', sport='nfl', event_id='1', start_pt='2026-12-19 13:00 PST',
                away='Chicago Bears', home='Buffalo Bills', pick='Buffalo Bills', pick_prob=0.75,
                market_home_spread=-3.0, model_home_spread=-3.6, market_ml_home=-160, market_ml_away=135,
                game_state='pre')
    base.update(kw)
    return base


def test_home_pick_keeps_home_spread_sign():
    f = sd.spread_fields(_row(), CAL)
    assert f['pick_side'] == 'home'
    assert f['pick_spread'] == -3.0
    assert f['pick_spread_label'] == 'Buffalo Bills -3'


def test_away_pick_flips_sign():
    f = sd.spread_fields(_row(sport='nhl', away='Dallas Stars', home='Winnipeg Jets', pick='Dallas Stars',
                              market_home_spread=1.5), CAL)
    assert f['pick_side'] == 'away'
    assert f['market_spread'] == 1.5
    assert f['pick_spread'] == -1.5
    assert f['pick_spread_label'] == 'Dallas Stars -1.5'
    g = sd.spread_fields(_row(sport='nba', away='Orlando Magic', home='Atlanta Hawks', pick='Orlando Magic',
                              market_home_spread=-4.5), CAL)
    assert g['pick_spread_label'] == 'Orlando Magic +4.5'


def test_missing_spread_and_unknown_side_show_dash():
    assert sd.spread_fields(_row(market_home_spread=None), CAL)['pick_spread_label'] == '—'
    assert sd.spread_fields(_row(market_home_spread=float('nan')), CAL)['pick_spread_label'] == '—'
    assert sd.spread_fields(_row(market_home_spread=''), CAL)['market_spread'] is None
    assert sd.spread_fields(_row(pick='Draw'), CAL)['pick_spread_label'] == '—'
    assert sd.format_spread(0.0) == 'PK'


def test_signal_status_from_calibration():
    assert sd.spread_fields(_row(sport='nhl'), CAL)['spread_signal_status'] == 'active'
    assert sd.spread_fields(_row(sport='nhl'), CAL)['spread_signal_label'] == 'Active signal'
    for sp in ('nfl', 'nba', 'cbb', 'cfb', 'soccer'):
        f = sd.spread_fields(_row(sport=sp), CAL)
        assert f['spread_signal_status'] == 'market_only' and f['spread_signal_label'] == 'Market line'
    # real config file: NHL active, zero-signal leagues market-only
    assert sd.spread_signal_status('nhl') == 'active'
    assert sd.spread_signal_status('NFL') == 'market_only'
    assert sd.spread_signal_status('cbb') == 'market_only'


def test_first_screen_api_fields_keep_four_lines():
    fs = build_first_screen_data(picks=[_row()], check_server=False)
    assert len(fs['lines']) == 4
    assert fs['best_pick_reason_word_count'] <= 10
    assert fs['market_spread'] == -3.0
    assert fs['pick_spread_label'] == 'Buffalo Bills -3'
    assert fs['spread_signal_status'] == 'market_only'
    assert fs['spread']['pick_spread'] == -3.0
    fs2 = build_first_screen_data(picks=[], check_server=False)
    assert len(fs2['lines']) == 4 and fs2['pick_spread_label'] == '—'
    json.dumps(fs, default=str)


def _csv(tmp_path, rows):
    p = tmp_path / 'picks-2026-12-19.csv'
    pd.DataFrame(rows).to_csv(p, index=False)
    return p


def test_daily_board_spread_rows_and_column(tmp_path):
    rows = [
        _row(),
        _row(sport='nhl', event_id='2', away='Dallas Stars', home='Winnipeg Jets', pick='Dallas Stars',
             market_home_spread=1.5, pick_prob=0.7),
        _row(sport='cbb', event_id='3', away='A Team', home='B Team', pick='B Team', market_home_spread=None,
             pick_prob=0.65),
    ]
    out = render_live_board(_csv(tmp_path, rows), tmp_path / 'board.html').read_text()
    assert '<th>Spread</th>' in out
    assert out.count('spread-row spread-row-card') == 3          # one spread row under each top-card moneyline
    assert out.count('class="spread-cell"') == 3
    assert 'Buffalo Bills -3<' in out
    assert 'Dallas Stars -1.5<' in out                # away pick sign flipped
    assert 'data-spread-status="active">Active signal<' in out
    assert 'data-spread-status="market_only">Market line<' in out
    assert '<strong class="spread-pick">—</strong>' in out
    # CLV injection still finds every pick after the spread column was added
    from qiso.clv_badges import inject_daily_clv
    inj = inject_daily_clv(out, slate_date='2026-12-19')
    assert inj.count('data-clv-status') >= 3


def _serve():
    server = ThreadingHTTPServer(('127.0.0.1', 0), __import__('web_service').Handler)
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    return server, th


def _get(server, path):
    with urllib.request.urlopen(f'http://127.0.0.1:{server.server_port}{path}') as r:
        return r.status, r.read().decode()


def test_routes_render_spreads():
    server, th = _serve()
    try:
        code, body = _get(server, '/api/first-screen')
        d = json.loads(body)
        assert code == 200 and len(d['lines']) == 4
        for k in ('market_spread', 'pick_spread_label', 'spread_signal_status'):
            assert k in d
        assert d['spread_signal_status'] in ('active', 'market_only')
        code, home = _get(server, '/')
        assert code == 200 and home.count('<li id="line-') == 4
        if d.get('best_pick'):
            m = re.search(r'<li id="line-3">(.*?)</li>', home, re.S)
            assert 'id="line-3-spread"' in m.group(1) and 'Spread:' in m.group(1)
            assert 'data-spread-status=' in m.group(1)
        assert 'id="clv-tracker"' in home
        code, daily = _get(server, '/daily')
        assert code == 200 and '<th>Spread</th>' in daily and 'spread-row' in daily
        assert 'clv-badge' in daily
    finally:
        server.shutdown(); server.server_close(); th.join()


def test_live_pick_json_spread_fields():
    import web_service
    f = web_service._spread_json(_row(sport='nhl', away='Dallas Stars', home='Winnipeg Jets',
                                      pick='Dallas Stars', market_home_spread=1.5))
    assert f['pick_spread_label'] == 'Dallas Stars -1.5' and f['spread_signal_status'] == 'active'
    g = web_service._spread_json(_row(market_home_spread=None))
    assert g['pick_spread_label'] == '—' and g['market_spread'] is None

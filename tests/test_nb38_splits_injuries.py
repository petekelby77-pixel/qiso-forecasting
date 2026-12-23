"""NB-38 tests: live ticket/money splits parsing + matching, sharp-divergence detection,
injury-adjustment math/rendering, and cold-start (bind-first) web startup."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qiso import sharp_splits as ss  # noqa: E402
from qiso import injury_adjust as ia  # noqa: E402


def _card(market, away, home, a_lbl, b_lbl, bets, money, start='2026-12-23T03:30:00Z', ev='nba/1'):
    def bar(p):
        a = '&nbsp;' if p[0] is None else f'{p[0]}%'
        b = '&nbsp;' if p[1] is None else f'{p[1]}%'
        return (f'<span class="trend-graph-percentage"> <span class="percentage-a" style="width:1%">{a}</span> '
                f'<span class="percentage-b" style="width:1%">{b}</span> </span> ')
    return (f'<div class="trend-card consensus consensus-table-{market}--0 " data-group="x"> <div class="event-header"> '
            f'<div class="team-pennant left small"> <span class="team-name"> <span>{away}</span> </span> </div> '
            f'<div class="event-info"> <a href="#"><span data-role="localtime" data-value="{start}"></span></a> </div> '
            f'<div class="team-pennant right small"> <span class="team-name"> <span>{home}</span> </span> </div> </div> '
            f'<div class="module-body"> <ul class="trend-graphs"> <li class="consensus active"> '
            f'<span class="trend-graph-chart" data-content=\'<div data-event="{ev}" data-market="{market}"></div>\'> '
            f'<span class="trend-graph-sides"> <strong> {a_lbl} </strong> <span>% of Bets</span> <strong> {b_lbl} </strong> </span> '
            + bar(bets) + bar(money) +
            '<span class="trend-graph-sides center"> <span>% of Money</span> </span> </span> </li> </ul> </div> </div> ')


PAGE = (_card('spread', 'Mavericks', 'Warriors', 'DAL (-3.5)', 'GSW (+3.5)', (46, 54), (65, 35))
        + _card('total', 'Mavericks', 'Warriors', 'Over <span> (o221.5) </span>', 'Under <span> (u221.5) </span>', (72, 28), (62, 38))
        + _card('moneyline', 'Mavericks', 'Warriors', 'DAL', 'GSW', (46, 54), (64, 36))
        + _card('spread', 'St. Thomas', 'Stanford', 'UST (+9.5)', 'STAN (-9.5)', (29, 71), (67, 33), ev='ncaab/2')
        + _card('moneyline', 'St. Thomas', 'Stanford', 'UST', 'STAN', (None, 98), (35, 65), ev='ncaab/2'))


def test_parse_consensus_cards():
    games = ss.parse_consensus_html(PAGE, 'nba')
    assert len(games) == 2
    g = games[0]
    sp = g['markets']['spread']
    assert sp['available'] and (sp['tickets_a'], sp['money_a']) == (46, 65)
    assert sp['side_a'] == 'DAL (-3.5)'
    assert g['markets']['total']['tickets_a'] == 72
    # Blank bar (no printed %) -> unavailable, never fabricated.
    assert games[1]['markets']['moneyline']['available'] is False


def test_sharp_divergence_detection():
    g = ss.parse_consensus_html(PAGE, 'nba')[0]
    sig = ss.sharp_signals(g)
    labels = {(s['market'], s['label'], s['tickets'], s['money']) for s in sig}
    assert ('spread', 'DAL (-3.5)', 46, 65) in labels
    assert ('moneyline', 'DAL', 46, 64) in labels
    assert not any(s['market'] == 'total' for s in sig)  # 62 - 72 < 15
    assert ss.sharp_signals(g, gap=25) == []
    st = ss.parse_consensus_html(PAGE, 'nba')[1]
    assert ss.sharp_signals(st)[0]['label'] == 'UST (+9.5)'


def test_matching_by_normalized_names_and_reversed_home_away():
    live = ss.parse_consensus_html(PAGE, 'nba') + [dict(x, sport='cbb') for x in ss.parse_consensus_html(PAGE, 'nba')]
    m = ss.match_game('nba', 'Dallas Mavericks', 'Golden State Warriors', None, live)
    assert m and m['home'] == 'Warriors'
    m2 = ss.match_game('cbb', 'Stanford Cardinal', 'St. Thomas Tommies', None, live)
    assert m2 and m2['swapped_home_away'] and m2['markets']['spread']['side_a'] == 'STAN (-9.5)'
    assert ss.match_game('nba', 'Boston Celtics', 'Miami Heat', None, live) is None
    html_na = ss.splits_cell_html('nba', 'Boston Celtics', 'Miami Heat', None, {'games': live})
    assert 'N/A' in html_na
    cell = ss.splits_cell_html('nba', 'Dallas Mavericks', 'Golden State Warriors', None, {'games': live})
    assert '46% tix / 65% $' in cell and 'Sharp: DAL (-3.5) (46% tix / 65% $)' in cell


def test_refresh_preserves_existing_public_side_panel(tmp_path):
    p = tmp_path / 'public_splits.json'
    p.write_text(json.dumps({'source': 'Steve Merril', 'games': [{'rank': 1}]}))
    live = ss.refresh_live_splits(['nba'], path=p, fetch=lambda url: PAGE)
    data = json.loads(p.read_text())
    assert data['source'] == 'Steve Merril' and data['games'] == [{'rank': 1}]
    assert live['source'].startswith('ScoresAndOdds') and live['fetched_at_utc']
    # Failed fetch keeps previous verified games instead of inventing any.
    def boom(url):
        raise OSError('offline')
    live2 = ss.refresh_live_splits(['nba'], path=p, fetch=boom)
    assert len(live2['games']) == 2 and live2['status']['nba'].startswith('failed')


def _feed():
    rows = []
    for pl, pos in [('Al Horford', 'C'), ('Draymond Green', 'F'), ('Stephen Curry', 'G'), ("De'Anthony Melton", 'G'),
                    ('Moses Moody', 'G'), ('Jimmy Butler III', 'F'), ('Kristaps Porzingis', 'C')]:
        rows.append({'team_id': '9', 'player': pl, 'position': pos, 'status': 'Out'})
    rows.append({'team_id': '9', 'player': 'Gary Payton II', 'position': 'G', 'status': 'Day-To-Day'})
    for pl, pos in [('Tarik Biberovic', 'F'), ('Jett Howard', 'G'), ('Sergio de Larrea', 'F'), ('Kyrie Irving', 'G'),
                    ('Dereck Lively II', 'C'), ('P.J. Washington', 'F')]:
        rows.append({'team_id': '6', 'player': pl, 'position': pos, 'status': 'Out'})
    return pd.DataFrame(rows)


def test_injury_counts_all_listed_outs_including_old_updates():
    outs = ia.team_outs(_feed(), 'nba', '9')
    assert len(outs) == 7 and 'Kristaps Porzingis' in {o['player'] for o in outs}
    assert len(ia.team_outs(_feed(), 'nba', '6')) == 6


def test_injury_math_direction_and_caps():
    d, hb, ab = ia.spread_delta('nba', ia.team_outs(_feed(), 'nba', '9'), ia.team_outs(_feed(), 'nba', '6'))
    assert 0 < d < 1.0  # home has one more out -> small move toward the away team
    many = [{'player': str(i), 'position': 'G'} for i in range(30)]
    d2, _, _ = ia.spread_delta('nba', many, [])
    assert d2 <= ia.NET_CAP['nba'] and ia.team_burden('nba', many) <= ia.TEAM_CAP['nba']
    assert ia.spread_delta('nba', [], ia.team_outs(_feed(), 'nba', '6'))[0] < 0
    # Home spread moving up (home worse) lowers P(home).
    assert ia.prob_shift('nba', 2.16, 2.0) < 0 < ia.prob_shift('nba', 2.16, -2.0)
    assert abs(ia.prob_shift('nba', 0.0, 7.0)) <= ia.PROB_SHIFT_CAP


def test_adjust_frame_preserves_raw_and_is_idempotent():
    df = pd.DataFrame([{'sport': 'nba', 'event_id': '401910171', 'away': 'Dallas Mavericks', 'home': 'Golden State Warriors',
                        'model_home_spread': 2.16, 'market_home_spread': 3.5, 'p_home': 0.3937, 'pick': 'Dallas Mavericks',
                        'pick_prob': 0.6063, 'ats_lean': 'Golden State Warriors +3.5', 'injury_flags': ''},
                       {'sport': 'cbb', 'event_id': '1', 'away': 'St. Thomas Tommies', 'home': 'Stanford Cardinal',
                        'model_home_spread': -3.05, 'market_home_spread': -9.5, 'p_home': 0.5977, 'pick': 'Stanford Cardinal',
                        'pick_prob': 0.5977, 'ats_lean': 'St. Thomas Tommies +9.5', 'injury_flags': ''}])
    ids = {('nba', '401910171'): ('9', '6')}
    feeds = {'nba': (_feed(), 'ok'), 'cbb': (None, 'no feed')}
    out = ia.adjust_frame(df, '2026-12-22', ids=ids, feeds=dict(feeds))
    r = out.iloc[0]
    assert r['inj_status'] == 'ADJUSTED' and r['raw_model_home_spread'] == 2.16
    assert r['model_home_spread'] == pytest.approx(2.16 + r['inj_spread_delta'])
    assert 'Kristaps Porzingis' in r['injury_flags'] and 'P.J. Washington' in r['injury_flags']
    assert out.iloc[1]['inj_status'] == 'UNAVAILABLE' and out.iloc[1]['model_home_spread'] == -3.05
    again = ia.adjust_frame(out, '2026-12-22', ids=ids, feeds=dict(feeds))
    pd.testing.assert_series_equal(again['model_home_spread'], out['model_home_spread'])
    badge = ia.injury_badge_html(out.iloc[0].to_dict())
    assert 'Injury-Adjusted' in badge and 'Adj: +' in badge and 'Stephen Curry' in badge
    assert 'unavailable' in ia.injury_badge_html(out.iloc[1].to_dict())


def test_stale_cfb_feed_is_unavailable(tmp_path):
    (tmp_path / 'cfb.csv').write_text('sport,team_id,team,player,position,status,out,questionable,key_position,updated,note\n'
                                      'cfb,57,Florida,X,WR,Out,True,False,False,2020-11-21T18:31Z,x\n')
    feed, note = ia.load_injury_feed('cfb', tmp_path)
    assert feed is None and 'stale' in note


def test_daily_board_renders_splits_and_injury_badge(tmp_path):
    import live_board
    out = tmp_path / 'board.html'
    live_board.render_live_board(ROOT / 'reports/daily/picks/picks-2026-12-22.csv', out)
    doc = out.read_text()
    assert 'splits-cell' in doc or 'Splits: N/A' in doc
    assert 'Injury-Adjusted' in doc or 'Injury adjustment' in doc
    assert 'rcr-sharp-splits-css' in doc


def _free_port():
    s = socket.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close()
    return port


def test_cold_start_binds_before_background_refresh():
    port = _free_port()
    env = dict(os.environ, PORT=str(port), QISO_STARTUP_DELAY='60')
    proc = subprocess.Popen([sys.executable, str(ROOT / 'web_service.py')], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        t0 = time.time()
        ok = {}
        deadline = t0 + 20
        while time.time() < deadline and len(ok) < 6:
            for path in ('/', '/daily', '/record', '/pros', '/pros-picks', '/healthz'):
                if path in ok:
                    continue
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{port}{path}', timeout=5) as resp:
                        if resp.status == 200:
                            ok[path] = time.time() - t0
                except Exception:
                    pass
            time.sleep(0.2)
        assert set(ok) == {'/', '/daily', '/record', '/pros', '/pros-picks', '/healthz'}, ok
        # Served while the background refresh is still in its startup delay.
        assert max(ok.values()) < 30
    finally:
        proc.terminate(); proc.wait(timeout=10)
    src = (ROOT / 'web_service.py').read_text()
    main = src[src.index("if __name__ == '__main__':"):]
    assert main.index('ThreadingHTTPServer(') < main.index('refresh_live_feeds, daemon=True')
    assert main.index('serve_forever') > main.index('ThreadingHTTPServer(')
    assert '_auto_migrate_postgres_on_startup()\n    import threading' not in src

"""Comprehensive unit tests covering all 19 QISO upgrades."""
from __future__ import annotations

import json
import threading
import urllib.request
from datetime import date, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from PIL import Image

from qiso.split_detector import SplitConfig, best_split_by_event, detect_splits, split_weight_multiplier
from qiso.edge_gate import EdgeGateConfig, evaluate_pick_gate
from qiso import totals_v3 as tv3
from qiso.soccer_policy import is_sport_active, sport_status
from qiso_watchdog import Watchdog, read_watchdog_stats
from qiso.clv_tracker import CLVTracker
from morning_brief import build_morning_brief, log_morning_brief
from qiso.bankroll_manager import BankrollConfig, BankrollManager
from line_move_alerts import AlertConfig, acknowledge_alert, active_alerts, dismiss_alert, evaluate_line_moves
from season_archive import compare_seasons, seal_season, verify_archive_integrity, view_archive
from drift_detector import DriftConfig, analyze_sport_drift
from share_card import generate_share_card
from parlay_builder import build_parlay
from injury_sync import merge_injury_sources, totals_v3_injury_points
from weather_adjust import compute_weather_adjustment
from prediction_loop import PredictionLoop
from voice_commands import build_first_screen_data, route_voice_command
from auto_deploy import deploy
from web_service import Handler, page, status
from qiso.daily_html import render_daily_html


def test_split_detector_threshold_and_weighting():
    market = {
        ('nfl', 'g1'): {
            'ml_home': -150, 'ml_away': 130,
            'spread_home': -3.0, 'spread_home_odds': -110, 'spread_away_odds': -110,
            'total': 45.5, 'total_over_odds': -110, 'total_under_odds': -110,
        },
        ('nba', 'g2'): {'ml_home': -110, 'ml_away': -110},
    }
    quotes = {
        ('nfl', 'g1', 'moneyline', 'home'): {'yes_bid': 0.60, 'yes_ask': 0.62, 'ticker': 'KXNFL-G1'},
        ('nfl', 'g1', 'total', 'over'): {'yes_bid': 0.52, 'yes_ask': 0.54, 'ticker': 'KXNFL-TOT'},
        ('nba', 'g2', 'moneyline', 'home'): {'yes_bid': 0.51, 'yes_ask': 0.515, 'ticker': 'KXNBA-G2'},
    }
    recs = detect_splits(market, quotes, threshold_pts=2.0)
    by_ev = best_split_by_event(recs)
    assert by_ev[('nfl', 'g1')].flagged is True
    assert by_ev[('nfl', 'g1')].abs_gap_pts >= 2.0
    assert by_ev[('nfl', 'g1')].lean_direction == 'kalshi_higher_home'
    assert by_ev[('nba', 'g2')].flagged is False
    assert split_weight_multiplier(by_ev[('nfl', 'g1')], SplitConfig()) > 1.2
    assert split_weight_multiplier(by_ev[('nba', 'g2')], SplitConfig()) == 1.0


def test_cbb_cfb_edge_gate_blocks_heavy_favorites_and_boosts_value():
    cfg = EdgeGateConfig()
    heavy = evaluate_pick_gate('cbb', model_prob=0.92, market_novig=0.89, pick_odds=-800, config=cfg)
    assert heavy.passed is False and heavy.is_heavy_favorite is True and heavy.weight_multiplier < 1.0
    value = evaluate_pick_gate('cbb', model_prob=0.52, market_novig=0.45, pick_odds=120, config=cfg)
    assert value.passed is True and value.weight_multiplier > 1.0
    no_edge = evaluate_pick_gate('cfb', model_prob=0.61, market_novig=0.60, pick_odds=-150, config=cfg)
    assert no_edge.passed is False


def test_totals_v3_pregame_z_and_promotion_gate():
    rng = np.random.default_rng(7)
    rows = []
    for d in range(60):
        day = date(2026, 1, 1) + timedelta(days=d)
        for k in range(2):
            mt = 220.0 + (20.0 if (d == 50 and k == 0) else rng.normal(0, 4.0))
            rows.append(dict(
                event_id=f'e{d}_{k}', date=str(day), home_team=str(k), away_team=str(k + 2),
                home_score=mt / 2 + rng.normal(0, 5), away_score=mt / 2 + rng.normal(0, 5),
                neutral_site=False, market_total=mt, actual_total=mt,
            ))
    df = pd.DataFrame(rows)
    p = tv3.ratings_v3(df)
    assert len(p) == len(df) and p['raw_total'].notna().all()
    z = tv3.trailing_market_z(df, min_history=20)
    assert z.iloc[:20].isna().all()
    assert abs(z.loc[df['event_id'] == 'e50_0'].iloc[0]) >= 2.0
    ok_bad, _ = tv3.should_promote_v3({'n': 100, 'hit_rate': 0.50, 'roi_110': -0.04}, 10.5, 11.0, 11.2)
    assert ok_bad is False
    ok_good, _ = tv3.should_promote_v3({'n': 60, 'hit_rate': 0.58, 'roi_110': 0.10}, 10.2, 11.0, 11.2)
    assert ok_good is True


def test_soccer_quarantined_from_active_picks():
    assert is_sport_active('soccer') is False
    assert sport_status('soccer') == 'quarantined_paper_only'
    assert is_sport_active('nfl') is True


def test_watchdog_restarts_and_logs(tmp_path):
    calls = {'restarts': 0}
    def fake_health(port):
        return (False, 'connection_refused') if calls['restarts'] == 0 else (True, 'ok')
    def fake_restart(port):
        calls['restarts'] += 1
        return True, 'restarted pid 999'

    wd = Watchdog(
        port=8742,
        log_path=tmp_path / 'watchdog.log',
        events_path=tmp_path / 'watchdog_events.jsonl',
        health_fn=fake_health,
        restart_fn=fake_restart,
    )
    ev1 = wd.check_once()
    assert ev1['restarted'] is True and ev1['status'] == 'restarted'
    ev2 = wd.check_once()
    assert ev2['restarted'] is False and ev2['status'] == 'healthy'
    assert (tmp_path / 'watchdog.log').exists()
    assert read_watchdog_stats(tmp_path / 'watchdog_events.jsonl')['total_restarts'] == 1


def test_clv_tracker_math_and_summary(tmp_path):
    tr = CLVTracker(tmp_path / 'clv.sqlite')
    try:
        tr.record_pick('nfl', 'e1', 'moneyline', 'home', pick_ml=-120, pick_opp_ml=100)
        clv_ml = tr.record_close('nfl', 'e1', 'moneyline', 'home', close_ml=-150, close_opp_ml=130)
        assert clv_ml['clv_prob_pts'] > 0
        tr.record_pick('nfl', 'e2', 'spread', 'home', pick_spread=-2.5)
        clv_sp = tr.record_close('nfl', 'e2', 'spread', 'home', close_spread=-4.0)
        assert clv_sp['clv_spread_pts'] == 1.5
        tr.record_pick('nba', 'e3', 'total', 'over', pick_total=220.5)
        clv_tot = tr.record_close('nba', 'e3', 'total', 'over', close_total=223.0)
        assert clv_tot['clv_total_pts'] == 2.5
        s = tr.summary()
        assert s['total_recorded'] == 3 and s['total_closed'] == 3
        assert s['overall']['pct_beat_close_prob'] == 1.0
    finally:
        tr.close()


def test_morning_brief_plain_english_and_logging(tmp_path):
    txt = build_morning_brief(
        yesterday={'overall_wins': 13, 'overall_losses': 15, 'winner_wins': 6, 'winner_losses': 8, 'ou_wins': 7, 'ou_losses': 7, 'high_conf_wins': 3, 'high_conf_losses': 0},
        season={'wins': 170, 'losses': 140},
        splits=[{'game': 'Dolphins at Packers', 'abs_gap_pts': 2.2, 'flagged': True}],
        server_status={'healthy': True, 'port': 8742, 'total_restarts': 0},
        today_slate=[{'sport': 'nfl', 'game': 'Dolphins at Packers', 'pick': 'Packers'}],
    )
    for forbidden in ('*', '#', '|', chr(96)):
        assert forbidden not in txt
    assert '13 and 15' in txt and 'Dolphins at Packers' in txt and '8742' in txt
    entry = log_morning_brief(txt, delivery_status='delivered', log_path=tmp_path / 'briefs.jsonl')
    assert entry['delivery_status'] == 'delivered'
    assert len((tmp_path / 'briefs.jsonl').read_text().strip().splitlines()) == 1


def test_bankroll_manager_sizing_caps_and_skips(tmp_path):
    mgr = BankrollManager(BankrollConfig(starting_bankroll=1000.0, max_bet_pct=0.05), log_path=tmp_path / 'bets.jsonl')
    b_high = mgr.size_bet('MIA @ GB', 'Packers', model_prob=0.72, market_prob=0.60, odds=-150, confidence='High', log=True)
    assert b_high.action == 'bet' and 0 < b_high.stake <= 50.0
    b_heavy = mgr.size_bet('Weak @ Strong', 'Strong', model_prob=0.95, market_prob=0.88, odds=-800, confidence='High', log=True)
    assert b_heavy.action == 'bet' and b_heavy.stake <= 15.0
    b_skip = mgr.size_bet('Even @ Match', 'Even', model_prob=0.51, market_prob=0.505, odds=-105, confidence='Low', log=True)
    assert b_skip.action == 'skip' and b_skip.stake == 0.0
    assert len((tmp_path / 'bets.jsonl').read_text().strip().splitlines()) == 3


def test_four_line_first_screen_and_dashboard_rendering():
    fs = build_first_screen_data(picks=[{'sport': 'nfl', 'away': 'Dolphins', 'home': 'Packers', 'pick': 'Packers', 'pick_prob': 0.75, 'sport_status': 'active'}])
    assert len(fs['lines']) == 4
    assert fs['best_pick_reason_word_count'] <= 10
    html_home = page(status())
    assert 'id="first-screen"' in html_home
    assert 'class="hidden-dash"' in html_home
    assert 'Read Aloud' in html_home and 'Open Full Dashboard' in html_home
    rep_html = render_daily_html({
        'as_of': '2026-12-19', 'metrics': [], 'markets': [],
        'forecasts': [{
            'sport': 'nfl', 'date': '2026-12-19', 'away_name': 'Dolphins', 'home_name': 'Packers',
            'away_score': 17.2, 'home_score': 24.8, 'home_spread': -7.6, 'total': 42.0,
            'p_home': 0.72, 'p_draw': 0.0, 'p_away': 0.28, 'score_probability_conflict': False,
            'margin_80pct_interval': [-21.400000000000006, 6.2], 'total_80pct_interval': [29.400000000000006, 74.0],
        }],
    })
    assert '[29.4, 74.0]' in rep_html and '29.400000000000006' not in rep_html and 'Research only' in rep_html


def test_voice_commands_all_core_intents(tmp_path):
    sample_picks = [
        {'sport': 'nfl', 'away': 'Dolphins', 'home': 'Packers', 'pick': 'Packers', 'pick_prob': 0.74, 'sport_status': 'active', 'dk_kalshi_split_flagged': True, 'dk_kalshi_max_gap_pts': 2.2, 'market_ml_home': -250, 'market_ml_away': 200},
    ]
    ctx = {'picks': sample_picks, 'alerts_path': tmp_path / 'a.json', 'cards_dir': tmp_path / 'cards', 'archive_dir': tmp_path / 'arch'}
    assert route_voice_command("show me today's NFL picks", ctx)['intent'] == 'picks'
    assert route_voice_command("yesterday's results", ctx)['intent'] == 'yesterday_results'
    assert route_voice_command("what moved overnight", ctx)['intent'] == 'splits'
    assert route_voice_command("what's my record", ctx)['intent'] == 'record_bankroll'
    assert route_voice_command("server status", ctx)['intent'] == 'server_status'
    assert route_voice_command("morning brief", ctx)['intent'] == 'morning_brief'
    assert route_voice_command("first screen", ctx)['intent'] == 'first_screen'
    sc = route_voice_command("make a share card for Packers", ctx)
    assert sc['intent'] == 'share_card' and Path(sc['data']['path']).exists()
    pb = route_voice_command("build a parlay with Giants, Ravens, Raiders, and Chiefs for $150", ctx)
    assert pb['intent'] == 'parlay' and pb['data']['n_legs'] == 4 and pb['data']['stake'] == 150.0


def test_line_move_alerts_spread_total_ml_and_dismiss(tmp_path):
    ap = tmp_path / 'alerts.json'
    locked = [
        {'event_id': '1', 'game': 'MIA @ GB', 'league': 'NFL', 'market': 'spread', 'pick': 'Packers -3.5', 'original_line': -3.5},
        {'event_id': '2', 'game': 'LAL @ BOS', 'league': 'NBA', 'market': 'total', 'pick': 'Over 225.5', 'original_line': 225.5},
        {'event_id': '3', 'game': 'KC @ BUF', 'league': 'NFL', 'market': 'moneyline', 'pick': 'Chiefs', 'original_line': 58.0},
        {'event_id': '4', 'game': 'NYG @ DAL', 'league': 'NFL', 'market': 'spread', 'pick': 'Giants +4.5', 'original_line': 4.5},
    ]
    current = {
        '1': {'DraftKings': {'spread': -1.0}},
        '2': {'DraftKings': {'total': 223.0}},
        '3': {'Kalshi': {'moneyline': 55.5}},
        '4': {'DraftKings': {'spread': 6.4}},
    }
    trig = evaluate_line_moves(locked, current, AlertConfig(), alerts_path=ap)
    assert len(trig) == 3
    evaluate_line_moves(locked, current, AlertConfig(), alerts_path=ap)
    assert len(active_alerts(ap)) == 3
    assert acknowledge_alert(trig[0]['id'], path=ap)['status'] == 'acknowledged'
    assert dismiss_alert(trig[1]['id'], path=ap)['status'] == 'dismissed'
    assert len(active_alerts(ap)) == 1


def test_season_archive_sealing_immutability_and_yoy(tmp_path):
    g25 = [{'game': 'A @ B', 'won': True, 'confidence': 'High', 'profit_units': 0.9, 'model_prob': 0.7}] * 6 + [{'game': 'C @ D', 'won': False, 'confidence': 'Med', 'profit_units': -1.0, 'model_prob': 0.8}] * 4
    g26 = [{'game': 'E @ F', 'won': True, 'confidence': 'High', 'profit_units': 0.9, 'model_prob': 0.7}] * 7 + [{'game': 'G @ H', 'won': False, 'confidence': 'Med', 'profit_units': -1.0, 'model_prob': 0.75}] * 3
    ch25 = seal_season('NFL', '2025', g25, archive_dir=tmp_path)
    assert verify_archive_integrity(ch25) is True
    with pytest.raises(FileExistsError):
        seal_season('NFL', '2025', g25, archive_dir=tmp_path)
    seal_season('NFL', '2026', g26, archive_dir=tmp_path)
    viewed = view_archive('NFL', '2026', archive_dir=tmp_path)
    assert viewed['verified'] is True and '70.0 percent' in viewed['plain_english_summary']
    assert 'up 10.0 percentage points' in compare_seasons('NFL', archive_dir=tmp_path)['spoken_comparison']


def test_auto_deploy_pass_block_and_rollback(tmp_path):
    lkg = tmp_path / 'lkg.json'
    alerts = tmp_path / 'deploy_alerts.json'
    r1 = deploy(lkg_path=lkg, alerts_path=alerts, test_fn=lambda: (True, '150 passed'), restart_fn=lambda p: (True, 'ok'), health_fn=lambda p: (True, 'healthy'), head_fn=lambda: 'aaa1111')
    assert r1['status'] == 'deployed' and json.loads(lkg.read_text())['commit_sha'] == 'aaa1111'
    restarted = {'called': False}
    r2 = deploy(lkg_path=lkg, alerts_path=alerts, test_fn=lambda: (False, '1 failed'), restart_fn=lambda p: (restarted.update(called=True) or (True, 'ok')), head_fn=lambda: 'bbb2222')
    assert r2['status'] == 'blocked_test_failure' and restarted['called'] is False and 'Deploy blocked' in r2['spoken_alert']
    health_calls = {'n': 0}
    rolled = {'sha': None}
    def hfn(p):
        health_calls['n'] += 1
        return (False, '/healthz 503') if health_calls['n'] == 1 else (True, 'ok')
    r3 = deploy(lkg_path=lkg, alerts_path=alerts, test_fn=lambda: (True, '150 passed'), restart_fn=lambda p: (True, 'ok'), health_fn=hfn, rollback_fn=lambda sha: (rolled.update(sha=sha) or (True, 'checked out')), head_fn=lambda: 'ccc3333')
    assert r3['status'] == 'rolled_back' and rolled['sha'] == 'aaa1111' and 'automatically rolled back' in r3['spoken_alert']


def test_drift_detector_stable_threshold_and_trend():
    stable = analyze_sport_drift('NFL', [1, 1, 0, 1] * 10, config=DriftConfig(window_size=20, step_size=10))
    assert stable['drift_detected'] is False
    dropped = analyze_sport_drift('NBA', [1] * 20 + [1, 0] * 10 + [0] * 12 + [1] * 8, config=DriftConfig(window_size=20, step_size=10))
    assert dropped['drift_detected'] is True and 'Drift alert for NBA' in dropped['spoken_alert']


def test_share_card_png_dimensions_and_fields(tmp_path):
    meta = generate_share_card('Dolphins @ Packers', 'NFL', 'Packers -6.5', confidence='Tier A', date_label='Saturday, Dec 19, 2026', output_dir=tmp_path)
    p = Path(meta['path'])
    assert p.exists()
    with Image.open(p) as im:
        assert im.size == (1200, 630)
    assert meta['confidence_tag'] == 'Tier A' and meta['game'] == 'Dolphins @ Packers'


def test_parlay_builder_math_caps_and_boise_state_error():
    res = build_parlay([
        {'pick': 'Giants', 'game': 'NYG @ DAL', 'league': 'NFL', 'odds': 150},
        {'pick': 'Ravens', 'game': 'BAL @ PIT', 'league': 'NFL', 'odds': -120},
    ], stake=100.0)
    assert res['valid'] is True and abs(res['combined_decimal_odds'] - (2.5 * (1 + 100 / 120))) < 0.01
    legs17 = [{'pick': f'T{i}', 'game': f'G{i}', 'league': 'NFL', 'odds': -110} for i in range(17)]
    r17 = build_parlay(legs17, stake=100.0)
    assert any('DraftKings caps parlays' in w for w in r17['book_warnings'])
    assert any('BetMGM caps parlays' in w for w in r17['book_warnings'])
    bad = build_parlay([
        {'pick': 'Boise State Over 76.5', 'game': 'Boise State @ CSU', 'league': 'CFB', 'market': 'total', 'line': 76.5, 'odds': -110},
        {'pick': 'Arsenal', 'game': 'Arsenal @ Chelsea', 'league': 'SOCCER', 'odds': -120},
    ], stake=50.0)
    assert bad['valid'] is False
    assert any('76.5' in w and 'data error' in w for w in bad['leg_warnings'])
    assert any('quarantined' in w for w in bad['leg_warnings'])


def test_injury_sync_merge_dedup_and_flags():
    espn = [
        {'league': 'NFL', 'team': 'CIN', 'player': 'Joe Burrow', 'position': 'QB', 'status': 'Out'},
        {'league': 'NBA', 'team': 'LAL', 'player': 'LeBron James', 'position': 'F', 'status': 'Questionable'},
    ]
    cbs = [
        {'league': 'NFL', 'team': 'CIN', 'player': 'Joe Burrow', 'position': 'QB', 'status': 'Questionable'},
        {'league': 'CFB', 'team': 'ALA', 'player': 'Star QB', 'position': 'QB', 'status': 'Out'},
    ]
    merged = merge_injury_sources(espn, cbs)
    assert len(merged) == 3
    by_name = {r['normalized_player']: r for r in merged}
    assert by_name['joe burrow']['status_conflict'] is True and by_name['joe burrow']['status'] == 'OUT'
    assert by_name['star qb']['single_source_only'] is True and by_name['star qb']['missing_from'] == ['espn']
    pts, reasons = totals_v3_injury_points(merged, 'NFL', 'CIN')
    assert pts == -2.5 and len(reasons) == 1


def test_weather_adjust_dome_vs_cincinnati_rain_and_log(tmp_path):
    logp = tmp_path / 'weather.jsonl'
    dome = compute_weather_adjustment('DET', 48.5, {'precip_type': 'heavy_rain', 'precip_prob': 90, 'wind_mph': 25, 'temp_f': 20}, game='GB @ DET', log_path=logp, log=True)
    assert dome['points_changed'] == 0.0 and dome['adjusted_total'] == 48.5
    cin_rain = compute_weather_adjustment('CIN', 47.0, {'precip_type': 'heavy_rain', 'precip_prob': 85, 'wind_mph': 8, 'temp_f': 50}, game='BAL @ CIN', log_path=logp, log=True)
    assert cin_rain['points_changed'] == -5.0 and cin_rain['adjusted_total'] == 42.0
    cle_snow = compute_weather_adjustment('CLE', 40.0, {'precip_type': 'snow', 'precip_prob': 80, 'wind_mph': 20, 'temp_f': 18}, game='PIT @ CLE', log_path=logp, log=True)
    assert cle_snow['points_changed'] <= -7.0
    assert len(logp.read_text().strip().splitlines()) == 3


def test_prediction_loop_and_http_endpoints(tmp_path):
    slate = [
        {'event_id': '1', 'league': 'NFL', 'away': 'Dolphins', 'home': 'Packers', 'game': 'Dolphins @ Packers', 'pick': 'Packers', 'line_display': '-6.5', 'confidence': 'Tier A', 'model_prob': 0.72, 'market_prob': 0.62, 'odds': -160, 'reason': 'Packers dominate at home'},
        {'event_id': '2', 'league': 'NBA', 'away': 'Kings', 'home': 'Lakers', 'game': 'Kings @ Lakers', 'pick': 'Lakers', 'line_display': '-4.5', 'confidence': 'Tier B', 'model_prob': 0.64, 'market_prob': 0.58, 'odds': -140, 'reason': 'Lakers rest advantage'},
        {'event_id': '3', 'league': 'NHL', 'away': 'Kings', 'home': 'Ducks', 'game': 'Kings @ Ducks', 'pick': 'Kings', 'line_display': '-135', 'confidence': 'Tier B', 'model_prob': 0.61, 'market_prob': 0.56, 'odds': -135, 'reason': 'strong road defense'},
    ]
    lp = tmp_path / 'locked.json'
    loop = PredictionLoop(slate, locked_path=lp)
    r1 = loop.handle_utterance('Packers vs Dolphins')
    assert r1['state'] == 'pitched' and r1['spoken_text'].endswith('Lock or skip?')
    r2 = loop.handle_utterance('lock it')
    assert r2['state'] == 'locked' and len(json.loads(lp.read_text())) == 1
    r3 = loop.handle_utterance('Kings')
    assert r3['state'] == 'clarify' and '?' in r3['spoken_text']
    r4 = loop.handle_utterance('NBA Lakers')
    assert r4['state'] == 'pitched'
    assert loop.handle_utterance('skip')['state'] == 'skipped'

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True); t.start()
    base = f'http://127.0.0.1:{server.server_port}'
    try:
        with urllib.request.urlopen(base + '/api/first-screen') as resp:
            d = json.load(resp)
            assert len(d['lines']) == 4 and d['best_pick_reason_word_count'] <= 10
        with urllib.request.urlopen(base + '/api/voice?q=server+status') as resp:
            v = json.load(resp)
            assert v['intent'] == 'server_status' and 'spoken_text' in v
        req = urllib.request.Request(
            base + '/api/parlay',
            data=json.dumps({'legs': [{'pick': 'Packers', 'game': 'MIA @ GB', 'league': 'NFL', 'odds': -150}], 'stake': 100}).encode(),
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        with urllib.request.urlopen(req) as resp:
            assert json.load(resp)['valid'] is True
    finally:
        server.shutdown(); server.server_close(); t.join()


def test_first_screen_prioritizes_marquee_over_non_d1_cbb_mismatch():
    from voice_commands import build_first_screen_data, select_best_pick
    slate = [
        {
            'sport': 'cbb',
            'start_pt': '2026-12-19 11:00 PST',
            'away': 'Great Lakes Christian Crusaders',
            'home': 'Western Michigan Broncos',
            'pick': 'Western Michigan Broncos',
            'pick_prob': 0.9994,
            'market_ml_home': float('nan'),
            'market_ml_away': float('nan'),
            'sport_status': 'active',
        },
        {
            'sport': 'nfl',
            'start_pt': '2026-12-19 17:20 PST',
            'away': 'Chicago Bears',
            'home': 'Buffalo Bills',
            'pick': 'Buffalo Bills',
            'pick_prob': 0.6827,
            'market_ml_home': -160.0,
            'market_ml_away': 135.0,
            'model_minus_novig': 0.0915,
            'sport_status': 'active',
        },
        {
            'sport': 'nba',
            'start_pt': '2026-12-19 18:00 PST',
            'away': 'Los Angeles Lakers',
            'home': 'Denver Nuggets',
            'pick': 'Denver Nuggets',
            'pick_prob': 0.72,
            'market_ml_home': -203.0,
            'market_ml_away': 168.0,
            'sport_status': 'active',
        },
    ]
    best = select_best_pick(slate, today_iso='2026-12-19')
    assert best is not None
    assert best['sport'] == 'nfl'
    assert best['pick'] == 'Buffalo Bills'

    fs = build_first_screen_data(picks=slate, check_server=False)
    assert 'Buffalo Bills' in fs['lines'][2]
    assert 'Great Lakes Christian' not in fs['lines'][2]
    assert fs['best_pick_reason_word_count'] <= 10


def test_first_screen_fallback_when_no_marquee_games_exist():
    from voice_commands import build_first_screen_data, select_best_pick
    non_marquee_slate = [
        {
            'sport': 'cbb',
            'start_pt': '2026-12-19 11:00 PST',
            'away': 'Great Lakes Christian Crusaders',
            'home': 'Western Michigan Broncos',
            'pick': 'Western Michigan Broncos',
            'pick_prob': 0.95,
            'market_ml_home': float('nan'),
            'market_ml_away': float('nan'),
            'sport_status': 'active',
        },
        {
            'sport': 'cbb',
            'start_pt': '2026-12-19 13:00 PST',
            'away': 'Piedmont Lions',
            'home': 'Charleston Southern Buccaneers',
            'pick': 'Charleston Southern Buccaneers',
            'pick_prob': 0.88,
            'market_ml_home': float('nan'),
            'market_ml_away': float('nan'),
            'sport_status': 'active',
        },
    ]
    best = select_best_pick(non_marquee_slate, today_iso='2026-12-19')
    assert best is not None
    assert best['pick'] == 'Western Michigan Broncos'
    fs = build_first_screen_data(picks=non_marquee_slate, check_server=False)
    assert 'Western Michigan Broncos' in fs['lines'][2]
    assert fs['best_pick_reason_word_count'] <= 10


def test_first_screen_filters_extreme_blowout_moneyline():
    from voice_commands import select_best_pick
    slate = [
        {
            'sport': 'nfl',
            'start_pt': '2026-12-19 14:00 PST',
            'away': 'Weak Team',
            'home': 'Super Team',
            'pick': 'Super Team',
            'pick_prob': 0.95,
            'market_ml_home': -1500.0,
            'market_ml_away': 900.0,
            'sport_status': 'active',
        },
        {
            'sport': 'cfb',
            'start_pt': '2026-12-19 16:30 PST',
            'away': 'Texas Tech Red Raiders',
            'home': 'Miami Hurricanes',
            'pick': 'Miami Hurricanes',
            'pick_prob': 0.65,
            'market_ml_home': -278.0,
            'market_ml_away': 225.0,
            'sport_status': 'active',
        },
    ]
    best = select_best_pick(slate, today_iso='2026-12-19')
    assert best is not None
    assert best['pick'] == 'Miami Hurricanes'


def test_ledger_db_dual_backend_and_migration_parity(tmp_path):
    from qiso.ledger_db import (
        backend_name,
        is_postgres_url,
        open_ledger_connection,
        translate_qmarks_to_pg,
    )
    from challenger.prospective_ledger import Ledger
    from migrate_ledger_to_postgres import migrate_sqlite_to_postgres
    from web_service import MANIFEST, ledger_status

    assert is_postgres_url('postgresql://user:secret@host/db') is True
    assert is_postgres_url('postgres://user:secret@host/db') is True
    assert is_postgres_url('data/ledger/prospective.db') is False
    assert backend_name('postgresql://u:p@h/db') == 'postgres'
    assert backend_name('') == 'sqlite'
    assert translate_qmarks_to_pg("SELECT * FROM t WHERE a=? AND b='what?' AND c=?") == "SELECT * FROM t WHERE a=%s AND b='what?' AND c=%s"

    # Build a synthetic source SQLite ledger and verify idempotent migration + parity
    src_path = tmp_path / 'src.db'
    dst_path = tmp_path / 'dst.db'
    ledger = Ledger(src_path, MANIFEST)
    ledger.record('NBA', 'evt-1', '2026-11-28T01:00:00Z', '2026-11-28T02:00:00Z', [0.6, 0.0, 0.4], [0.5, 0.0, 0.5])
    ledger.settle('NBA', 'evt-1', '2026-11-28T04:00:00Z', 0)
    ledger.record('NFL', 'evt-2', '2026-11-28T01:00:00Z', '2026-11-28T03:00:00Z', [0.7, 0.0, 0.3], [0.6, 0.0, 0.4])
    ledger.db.close()

    # Run migration twice against target connection to prove idempotency + exact row-count parity
    target_conn = open_ledger_connection(path=dst_path, read_only=False, init_schema=True)
    try:
        res1 = migrate_sqlite_to_postgres(sqlite_path=src_path, target_conn=target_conn)
        assert res1['parity_ok'] is True
        assert res1['source_counts'] == {'forecasts': 2, 'settlements': 1}
        assert res1['target_counts'] == {'forecasts': 2, 'settlements': 1}
        assert res1['inserted_counts'] == {'forecasts': 2, 'settlements': 1}

        res2 = migrate_sqlite_to_postgres(sqlite_path=src_path, target_conn=target_conn)
        assert res2['parity_ok'] is True
        assert res2['inserted_counts'] == {'forecasts': 0, 'settlements': 0}
        assert res2['target_counts'] == {'forecasts': 2, 'settlements': 1}
    finally:
        target_conn.close()

    st = ledger_status(dst_path, MANIFEST)
    assert st['state'] == 'available'
    assert st['backend'] == 'sqlite'
    assert st['persistent'] is False
    assert st['sports']['NBA']['settled'] == 1
    assert st['sports']['NFL']['pending'] == 1


def test_ledger_migration_rejects_conflicting_existing_row(tmp_path):
    from challenger.prospective_ledger import Ledger
    from migrate_ledger_to_postgres import migrate_sqlite_to_postgres
    from web_service import MANIFEST

    source_a = tmp_path / 'source-a.db'
    source_b = tmp_path / 'source-b.db'
    target = tmp_path / 'target.db'

    first = Ledger(source_a, MANIFEST)
    first.record('NBA', 'same-event', '2026-11-28T01:00:00Z',
                 '2026-11-28T02:00:00Z', [0.6, 0.0, 0.4])
    first.db.close()

    conflicting = Ledger(source_b, MANIFEST)
    conflicting.record('NBA', 'same-event', '2026-11-28T01:00:00Z',
                       '2026-11-28T02:00:00Z', [0.7, 0.0, 0.3])
    conflicting.db.close()

    from challenger.ledger_db import open_ledger_connection
    target_conn = open_ledger_connection(path=target, read_only=False, init_schema=True)
    try:
        migrated = migrate_sqlite_to_postgres(sqlite_path=source_a, target_conn=target_conn)
        assert migrated['parity_ok'] is True
        assert migrated['row_verification']['checked_counts']['forecasts'] == 1

        with pytest.raises(RuntimeError, match='Row-level parity check failed'):
            migrate_sqlite_to_postgres(sqlite_path=source_b, target_conn=target_conn)
    finally:
        target_conn.close()

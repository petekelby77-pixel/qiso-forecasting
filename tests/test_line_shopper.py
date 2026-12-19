"""Tests for qiso.line_shopper (offline; no network)."""
import json
from datetime import date

import pytest

from qiso import line_shopper as ls


# ---------------------------------------------------------------- conversions
def test_american_to_implied():
    assert ls.american_to_implied(-110) == pytest.approx(110 / 210)
    assert ls.american_to_implied('+150') == pytest.approx(0.4)
    assert ls.american_to_implied('EVEN') == pytest.approx(0.5)
    assert ls.american_to_implied(100) == pytest.approx(0.5)
    assert ls.american_to_implied(None) is None
    assert ls.american_to_implied('abc') is None
    assert ls.american_to_implied(50) is None  # not a valid American price


def test_cents_to_prob():
    assert ls.cents_to_prob(54) == pytest.approx(0.54)
    assert ls.cents_to_prob('0.5400') == pytest.approx(0.54)
    assert ls.cents_to_prob(0.27) == pytest.approx(0.27)
    assert ls.cents_to_prob(0) is None
    assert ls.cents_to_prob(None) is None
    assert ls.cents_to_prob(100) is None


def test_devig_multiplicative_sums_to_one():
    a, b = ls.american_to_implied(-110), ls.american_to_implied(-110)
    fair = ls.devig_multiplicative([a, b])
    assert fair == pytest.approx([0.5, 0.5])
    assert sum(fair) == pytest.approx(1.0)
    assert ls.overround([a, b]) == pytest.approx(2 * 110 / 210 - 1)
    fav = ls.devig_multiplicative([ls.american_to_implied(-200), ls.american_to_implied(+170)])
    assert fav[0] > 0.6 and sum(fav) == pytest.approx(1.0)
    assert ls.devig_multiplicative([0.5, None]) is None


def test_exchange_devig_uses_asks():
    # Kalshi YES ask 55c / NO ask 47c -> overround 2c
    fair = ls.devig_multiplicative([ls.cents_to_prob('0.55'), ls.cents_to_prob(47)])
    assert fair[0] == pytest.approx(0.55 / 1.02)
    assert sum(fair) == pytest.approx(1.0)


# ---------------------------------------------------------------- names / matching
def _game():
    return ls.Game('nba', '1', '2026-12-20T01:00Z', 'Los Angeles Clippers', 'New York Knicks',
                   ['Los Angeles Clippers', 'Clippers', 'LA', 'LAC'], ['New York Knicks', 'Knicks', 'NY', 'NYK'], 'LAC', 'NYK')


def test_name_matching_handles_kalshi_initials_and_nicknames():
    g = _game()
    assert ls.name_matches('Los Angeles C', g.home_aliases)
    assert not ls.name_matches('Los Angeles L', g.home_aliases)
    assert ls.name_matches('Knicks', g.away_aliases)
    assert ls.name_matches('Ohio St.', ['Ohio State Buckeyes', 'Ohio State'])
    cbb = ls.Game('cbb', '2', '2026-12-19T20:00Z', 'Georgetown Hoyas', 'Seton Hall Pirates',
                  ['Georgetown Hoyas', 'Georgetown', 'GTWN'], ['Seton Hall Pirates', 'Seton Hall', 'HALL'])
    hit = ls.match_game([cbb], 'cbb', 'Seton Hall', 'Georgetown', date(2026, 12, 19))
    assert hit is not None and hit[0] is cbb and hit[1] is False
    hit = ls.match_game([cbb], 'cbb', 'Georgetown', 'Seton Hall', date(2026, 12, 19))
    assert hit is not None and hit[1] is True


def test_match_game_refuses_ambiguous_or_wrong_date():
    a = ls.Game('cbb', '1', '2026-12-19T20:00Z', 'Miami Hurricanes', 'Duke Blue Devils', ['Miami Hurricanes', 'Miami'], ['Duke Blue Devils', 'Duke'])
    b = ls.Game('cbb', '2', '2026-12-19T22:00Z', 'Miami (OH) RedHawks', 'Duke Blue Devils', ['Miami (OH) RedHawks', 'Miami (OH)'], ['Duke Blue Devils', 'Duke'])
    assert ls.match_game([a, b], 'cbb', 'Duke', 'Miami', date(2026, 12, 19)) is None
    assert ls.match_game([a], 'cbb', 'Duke', 'Miami', date(2026, 12, 25)) is None
    assert ls.match_game([a], 'nba', 'Duke', 'Miami', date(2026, 12, 19)) is None


# ---------------------------------------------------------------- analysis helpers
def _mk_game():
    return ls.Game('nfl', 'E1', '2026-12-19T22:00Z', 'Home Team', 'Away Team',
                   ['Home Team'], ['Away Team'], 'HOM', 'AWY')


def _quotes(book, home_odds=None, away_odds=None, probs=None, market='moneyline', line=None, lines=None):
    g = _mk_game()
    out = []
    sides = ('over', 'under') if market == 'total' else ('home', 'away')
    if probs is None:
        raw = {sides[0]: ls.american_to_implied(home_odds), sides[1]: ls.american_to_implied(away_odds)}
        labels = {sides[0]: ls.fmt_american(home_odds), sides[1]: ls.fmt_american(away_odds)}
    else:
        raw = {sides[0]: probs[0], sides[1]: probs[1]}
        labels = {s: f'{raw[s] * 100:.0f}c' for s in sides}
    if lines is None:
        lines = {s: line for s in sides} if market != 'spread' else {sides[0]: line, sides[1]: None if line is None else -line}
    ls.add_pair(out, book, g, market, sides, raw, labels, lines)
    return out


def _row(res, side):
    return [r for r in res['rows'] if r['side'] == side][0]


def test_cross_book_gap_flagged_at_or_above_1_5_pts():
    g = _mk_game()
    # DK devig home ~ 50%; Kalshi devig home ~ 53% -> gap ~3 pts
    q = _quotes('draftkings', -110, -110) + _quotes('kalshi', probs=(0.535, 0.475))
    res = ls.analyze([g], q, {})
    r = _row(res, 'home')
    assert r['n_books'] == 2
    assert r['gap_pts'] >= 1.5
    assert r['misprice'] is True
    assert len(res['misprices']) == 2  # both sides of the market show the same gap


def test_cross_book_gap_below_1_5_pts_ignored():
    g = _mk_game()
    q = _quotes('draftkings', -110, -110) + _quotes('kalshi', probs=(0.505, 0.495))
    res = ls.analyze([g], q, {})
    r = _row(res, 'home')
    assert r['gap_pts'] < 1.5
    assert r['misprice'] is False
    assert res['misprices'] == []


def test_gap_threshold_is_configurable():
    g = _mk_game()
    q = _quotes('draftkings', -110, -110) + _quotes('kalshi', probs=(0.52, 0.48))
    assert _row(ls.analyze([g], q, {}), 'home')['misprice'] is True
    assert _row(ls.analyze([g], q, {}, ls.ShopConfig(gap_threshold=0.03)), 'home')['misprice'] is False


def test_spreads_only_compared_at_same_line():
    g = _mk_game()
    q = _quotes('draftkings', -110, -110, market='spread', line=-3.5) + \
        _quotes('pinnacle', -200, +170, market='spread', line=-3.0)
    res = ls.analyze([g], q, {})
    assert all(r['n_books'] == 1 for r in res['rows'])
    assert res['misprices'] == []


def test_actionable_when_model_clears_vig_and_shopping_value():
    g = _mk_game()
    q = _quotes('draftkings', +120, -140) + _quotes('pinnacle', +105, -125)
    models = {('nfl', 'E1'): {'p_home': 0.52, 'p_away': 0.48}}
    res = ls.analyze([g], q, models)
    r = _row(res, 'home')
    assert r['best_book'] == 'draftkings'          # +120 is the cheaper price
    assert r['best_raw_pct'] == pytest.approx(45.45, abs=0.01)
    assert r['model_clears_vig'] is True
    assert r['shopping_value_confirmed'] is True
    assert r['actionable'] is True
    assert res['alerts'] == [r['alert']]


def test_not_actionable_when_model_trapped_inside_vig():
    g = _mk_game()
    # best raw implied ~47.6%; model 48.5% -> edge 0.9 pts < 1.5
    q = _quotes('draftkings', +110, -130) + _quotes('pinnacle', -105, -115)
    models = {('nfl', 'E1'): {'p_home': 0.485, 'p_away': 0.515}}
    r = _row(ls.analyze([g], q, models), 'home')
    assert r['edge_after_vig_pts'] < 1.5
    assert r['model_clears_vig'] is False
    assert r['actionable'] is False


def test_not_actionable_when_books_agree_even_if_model_likes_it():
    g = _mk_game()
    q = _quotes('draftkings', +120, -140) + _quotes('pinnacle', +120, -140)
    models = {('nfl', 'E1'): {'p_home': 0.60, 'p_away': 0.40}}
    r = _row(ls.analyze([g], q, models), 'home')
    assert r['model_clears_vig'] is True
    assert r['shopping_value_confirmed'] is False
    assert r['actionable'] is False
    assert 'books agree' in r['reason']


def test_single_book_never_actionable():
    g = _mk_game()
    q = _quotes('draftkings', +150, -170)
    models = {('nfl', 'E1'): {'p_home': 0.60, 'p_away': 0.40}}
    r = _row(ls.analyze([g], q, models), 'home')
    assert r['actionable'] is False and r['n_books'] == 1


def test_no_model_means_not_actionable():
    g = _mk_game()
    q = _quotes('draftkings', +120, -140) + _quotes('pinnacle', +100, -120)
    r = _row(ls.analyze([g], q, {}), 'home')
    assert r['model_pct'] is None and r['actionable'] is False


def test_alert_text_has_game_both_lines_gap_and_edge():
    g = _mk_game()
    q = _quotes('draftkings', +120, -140) + _quotes('pinnacle', +105, -125)
    models = {('nfl', 'E1'): {'p_home': 0.52, 'p_away': 0.48}}
    r = _row(ls.analyze([g], q, models), 'home')
    a = r['alert']
    assert 'NFL' in a and 'Away Team at Home Team' in a and 'Home Team moneyline' in a
    assert 'DraftKings +120' in a and 'Pinnacle +105' in a
    assert 'Cross-book gap after removing vig' in a and f"{r['gap_pts']:.1f} pts" in a
    assert 'estimated edge after vig' in a and f"{r['edge_after_vig_pts']:+.1f} pts" in a


def test_main_line_marking_uses_draftkings_line():
    g = _mk_game()
    q = _quotes('draftkings', -110, -110, market='spread', line=-3.5)
    q += _quotes('pinnacle', -105, -115, market='spread', line=-3.5)
    q += _quotes('pinnacle', +150, -180, market='spread', line=-6.5)
    q += _quotes('kalshi', probs=(0.3, 0.72), market='spread', line=-6.5)
    res = ls.analyze([g], q, {})
    mains = {r['line'] for r in res['rows'] if r['main_line'] and r['side'] == 'home'}
    assert mains == {-3.5}


def test_spread_and_total_model_approx():
    f = {'home_spread': -3.0, 'margin_80pct_interval': [-19.0, 19.0], 'total': 45.0, 'total_80pct_interval': [30.0, 60.0]}
    p, src = ls.model_prob(f, 'spread', 'home', -3.0)
    assert p == pytest.approx(0.5, abs=1e-9) and 'calibrated' in src
    # Legacy (uncalibrated) normal curve still leans toward the projection.
    p_dog, _ = ls.model_prob(f, 'spread', 'home', +3.0, calibration=None)
    assert p_dog > 0.5
    # Calibrated curve: no sport given -> default slope 0 -> flat 50% (no fake lean).
    p_dog_cal, src = ls.model_prob(f, 'spread', 'home', +3.0)
    assert p_dog_cal == pytest.approx(0.5) and 'calibrated' in src
    po, _ = ls.model_prob(f, 'total', 'over', 45.0)
    pu, _ = ls.model_prob(f, 'total', 'under', 45.0)
    assert po == pytest.approx(0.5) and pu == pytest.approx(0.5)


# ---------------------------------------------------------------- feed parsers (offline fixtures)
def test_collect_espn_parses_draftkings_only():
    payload = {'events': [{'id': 'E1', 'date': '2026-12-19T22:00Z', 'competitions': [{
        'date': '2026-12-19T22:00Z', 'status': {'type': {'state': 'pre'}},
        'competitors': [
            {'homeAway': 'home', 'team': {'displayName': 'Home Team', 'abbreviation': 'HOM'}},
            {'homeAway': 'away', 'team': {'displayName': 'Away Team', 'abbreviation': 'AWY'}}],
        'odds': [
            {'provider': {'name': 'DraftKings'},
             'moneyline': {'home': {'close': {'odds': '-150'}}, 'away': {'close': {'odds': '+130'}}},
             'pointSpread': {'home': {'close': {'line': '-3.5', 'odds': '-110'}}, 'away': {'close': {'line': '+3.5', 'odds': '-110'}}},
             'total': {'over': {'close': {'line': 'o44.5', 'odds': '-105'}}, 'under': {'close': {'line': 'u44.5', 'odds': '-115'}}}},
            {'provider': {'name': 'OtherBook'},
             'moneyline': {'home': {'close': {'odds': '-140'}}, 'away': {'close': {'odds': '+120'}}}},
        ]}]}]}
    games, quotes, status = ls.collect_espn(date(2026, 12, 19), ['nfl'], fetch=lambda u: payload)
    assert len(games) == 1 and status['nfl'].startswith('ok')
    assert {q.book for q in quotes} == {'draftkings'}
    assert {(q.market, q.side) for q in quotes} == {('moneyline', 'home'), ('moneyline', 'away'), ('spread', 'home'),
                                                   ('spread', 'away'), ('total', 'over'), ('total', 'under')}
    sp = [q for q in quotes if q.market == 'spread' and q.side == 'away'][0]
    assert sp.line == 3.5


def test_collect_kalshi_spread_and_total_mapping():
    games = [ls.Game('nfl', 'E1', '2026-12-19T22:00Z', 'Philadelphia Eagles', 'Seattle Seahawks',
                     ['Philadelphia Eagles', 'Eagles', 'PHI'], ['Seattle Seahawks', 'Seahawks', 'SEA'], 'PHI', 'SEA')]

    def fetch(url):
        if 'KXNFLGAME' in url:
            return {'events': [{'event_ticker': 'KXNFLGAME-26DEC19SEAPHI', 'title': 'Seattle vs Philadelphia',
                                'sub_title': 'SEA vs PHI (Dec 19)', 'markets': [
                                    {'status': 'active', 'yes_sub_title': 'Philadelphia', 'yes_ask_dollars': '0.16', 'no_ask_dollars': '0.85', 'yes_bid_dollars': '0.15'},
                                    {'status': 'active', 'yes_sub_title': 'Seattle', 'yes_ask_dollars': '0.85', 'no_ask_dollars': '0.16', 'yes_bid_dollars': '0.84'}]}]}
        if 'KXNFLSPREAD' in url:
            return {'events': [{'event_ticker': 'x', 'title': 'Seattle vs Philadelphia: Spread', 'sub_title': 'SEA vs PHI (Dec 19)',
                                'markets': [{'status': 'active', 'yes_sub_title': 'Seattle wins by over 10.5 points', 'floor_strike': 10.5,
                                             'yes_ask_dollars': '0.45', 'no_ask_dollars': '0.57', 'yes_bid_dollars': '0.44'}]}]}
        if 'KXNFLTOTAL' in url:
            return {'events': [{'event_ticker': 'y', 'title': 'Seattle vs Philadelphia: Total Points', 'sub_title': 'SEA vs PHI (Dec 19)',
                                'markets': [{'status': 'active', 'yes_sub_title': 'Over 39.5 points', 'floor_strike': 39.5,
                                             'yes_ask_dollars': '0.52', 'no_ask_dollars': '0.50', 'yes_bid_dollars': '0.51'}]}]}
        return {'events': []}

    quotes, status = ls.collect_kalshi(games, ['nfl'], fetch=fetch)
    ml_home = [q for q in quotes if q.market == 'moneyline' and q.side == 'home'][0]
    assert ml_home.raw == pytest.approx(0.16)
    sea = [q for q in quotes if q.market == 'spread' and q.side == 'away'][0]
    phi = [q for q in quotes if q.market == 'spread' and q.side == 'home'][0]
    assert sea.line == -10.5 and phi.line == 10.5 and phi.raw == pytest.approx(0.57)
    over = [q for q in quotes if q.market == 'total' and q.side == 'over'][0]
    assert over.line == 39.5 and over.raw == pytest.approx(0.52)


def test_feed_failure_is_logged_not_fatal():
    def boom(url):
        raise OSError('down')
    games, quotes, status = ls.collect_espn(date(2026, 12, 19), ['nfl'], fetch=boom)
    assert games == [] and quotes == [] and status['nfl'].startswith('error')


def test_scan_writes_alert_log(tmp_path):
    def fake(url):
        if 'espn' in url:
            return {'events': []}
        return {'events': []}
    log = tmp_path / 'logs' / 'line_shop_alerts.json'
    out = ls.scan(date(2026, 12, 19), ['nfl'], fetch=fake, log_path=log)
    assert log.exists()
    saved = json.loads(log.read_text())
    assert saved['alerts'] == [] and out['actionable_count'] == 0
    assert 'kalshi' in out['feeds']


# ---------------------------------------------------------------- empirical recalibration
def _cbb_spread_forecast(margin_home):
    return {'sport': 'cbb', 'home_spread': -margin_home, 'margin_80pct_interval': [-20.0, 20.0],
            'total': 140.0, 'total_80pct_interval': [116.0, 164.0]}


def test_calibration_file_loads_and_is_flat_where_no_signal():
    cal = ls.load_calibration()
    assert cal is not None and 'markets' in cal
    for mk in ('spread', 'total'):
        assert mk in cal['markets']
        for sport, prm in cal['markets'][mk]['sports'].items():
            assert prm['slope'] >= 0.0          # monotone
            assert prm['intercept'] == 0.0      # symmetric about 50%
    assert cal['markets']['spread']['sports']['cbb']['slope'] == 0.0
    assert cal['markets']['total']['sports']['cbb']['slope'] == 0.0


def test_even_money_spread_and_total_never_become_locks():
    # Old curve: CBB projection ~15 pts off the line -> ~83% "lock". Calibrated: stays at 50%.
    f = _cbb_spread_forecast(8.0)
    legacy, _ = ls.legacy_model_prob(f, 'spread', 'home', +7.0)   # home projected by 8, line +7 -> D = +15
    assert legacy > 0.80
    for line in (-7.0, -3.0, 0.0, 4.0, 12.0):
        for side in ('home', 'away'):
            ln = line if side == 'home' else -line
            p, src = ls.model_prob(f, 'spread', side, ln)
            assert p == pytest.approx(0.5) and 'calibrated' in src
    ft = dict(f, total=156.0)
    legacy_o, _ = ls.legacy_model_prob(ft, 'total', 'over', 141.5)
    assert legacy_o > 0.75
    for line in (130.5, 141.5, 150.5, 165.5):
        po, _ = ls.model_prob(ft, 'total', 'over', line)
        pu, _ = ls.model_prob(ft, 'total', 'under', line)
        assert po == pytest.approx(0.5) and pu == pytest.approx(0.5)


def test_small_to_moderate_projection_differences_stay_near_50():
    for sport in ('cbb', 'cfb', 'nba', 'nfl'):
        for diff in (0.5, 1.5, 3.0, 6.0):
            f = dict(_cbb_spread_forecast(diff), sport=sport)   # market line 0 -> D = diff
            p, _ = ls.model_prob(f, 'spread', 'home', 0.0)
            assert 0.5 <= p <= 0.55
            ft = dict(f, total=150.0 + diff)
            po, _ = ls.model_prob(ft, 'total', 'over', 150.0)
            assert 0.5 <= po <= 0.55


def test_calibrated_curve_monotone_and_symmetric():
    cal = ls.load_calibration()
    for sport in ('cbb', 'nhl', 'nba', 'unknown'):
        for mk in ('spread', 'total'):
            ps = [ls.calibrated_prob(cal, sport, mk, d) for d in [x / 2 for x in range(-40, 41)]]
            assert all(b >= a - 1e-12 for a, b in zip(ps, ps[1:]))
            for d in (0.5, 2.0, 7.5, 15.0):
                assert ls.calibrated_prob(cal, sport, mk, d) + ls.calibrated_prob(cal, sport, mk, -d) == pytest.approx(1.0)
            assert ls.calibrated_prob(cal, sport, mk, 0.0) == pytest.approx(0.5)


def test_nhl_spread_keeps_small_empirical_signal():
    cal = ls.load_calibration()
    p = ls.calibrated_prob(cal, 'nhl', 'spread', 1.0)
    assert 0.5 < p < 0.65          # real but modest signal, far from a lock
    legacy = ls._phi(1.0 / (ls.MARGIN_80_WIDTH['nhl'] / (2 * ls.Z80)))
    assert p < legacy


def test_moneyline_unchanged_by_calibration():
    f = {'sport': 'cbb', 'p_home': 0.7, 'p_away': 0.3}
    assert ls.model_prob(f, 'moneyline', 'home', None) == ls.legacy_model_prob(f, 'moneyline', 'home', None)


def test_fit_calibration_from_settled_flat_when_no_signal_and_signal_when_real():
    import random
    rng = random.Random(7)
    noise = [(rng.uniform(-15, 15), rng.randint(0, 1)) for _ in range(800)]
    signal = []
    for _ in range(800):
        d = rng.uniform(-2, 2)
        p = 1 / (1 + pow(2.718281828, -1.2 * d))
        signal.append((d, 1 if rng.random() < p else 0))
    cal = ls.fit_calibration_from_settled({'spread': {'cbb': noise, 'nhl': signal}, 'total': {'cbb': noise}})
    assert cal['markets']['spread']['sports']['cbb']['slope'] == 0.0
    assert cal['markets']['total']['sports']['cbb']['slope'] == 0.0
    assert cal['markets']['spread']['sports']['nhl']['slope'] > 0.5
    # negative empirical slope is clamped to 0 (monotone)
    anti = [(d, 0 if d > 0 else 1) for d, _ in noise]
    cal2 = ls.fit_calibration_from_settled({'spread': {'nba': anti}})
    assert cal2['markets']['spread']['sports']['nba']['slope'] == 0.0


def test_custom_calibration_and_missing_file(tmp_path):
    f = _cbb_spread_forecast(8.0)
    assert ls.load_calibration(tmp_path / 'missing.json') is None
    p_legacy, src = ls.model_prob(f, 'spread', 'home', +7.0, calibration=None)
    assert p_legacy > 0.8 and 'approx' in src
    custom = {'markets': {'spread': {'sports': {'cbb': {'slope': 0.1, 'intercept': 0.0}}}}}
    p, src = ls.model_prob(f, 'spread', 'home', +7.0, calibration=custom)
    assert p == pytest.approx(1 / (1 + pow(2.718281828, -1.5)), abs=1e-6) and 'calibrated' in src
    path = tmp_path / 'cal.json'
    path.write_text(json.dumps(custom))
    assert ls.load_calibration(path) == custom
    # shipped config round-trips through the loader
    assert ls.load_calibration(ls.CALIBRATION_PATH)['version'] == 1


# ---------------------------------------------------------------- zero-signal alert gate
def _gate_game(sport):
    return ls.Game(sport, 'G1', '2026-12-20T01:00Z', 'Home Team', 'Away Team',
                   ['Home Team', 'Home'], ['Away Team', 'Away'], 'HOM', 'AWY')


def _gate_quotes(market, line_home):
    """Two books quoting the same market; DraftKings gives the cheap price on the home/over side."""
    sides = ('home', 'away') if market == 'spread' else ('over', 'under')
    out = []
    for book, a, b in (('draftkings', 0.44, 0.58), ('pinnacle', 0.50, 0.54)):
        for side, raw, ln in ((sides[0], a, line_home), (sides[1], b, -line_home if market == 'spread' else line_home)):
            out.append(ls.Quote(book, 'x', 'G1', market, side, ln, raw, f'{int(round(raw * 100))}c', raw / 1.02))
    return out


def _gate_model(sport):
    return {(sport, 'G1'): {'sport': sport, 'p_home': 0.60, 'p_away': 0.40, 'home_spread': -3.0,
                            'margin_80pct_interval': [-20.0, 20.0], 'total': 45.0,
                            'total_80pct_interval': [30.0, 60.0]}}


def _gate_rows(sport, market):
    g = ls.Game(sport, 'G1', '2026-12-20T01:00Z', 'Home Team', 'Away Team', ['Home Team'], ['Away Team'], 'HOM', 'AWY')
    quotes = _gate_quotes(market, -3.0 if market == 'spread' else 45.0)
    for q in quotes:
        object.__setattr__(q, 'sport', sport)
    res = ls.analyze([g], quotes, _gate_model(sport))
    return res


@pytest.mark.parametrize('sport', ['cbb', 'cfb', 'nfl', 'nba', 'nhl'])
@pytest.mark.parametrize('market', ['spread', 'total'])
def test_zero_signal_spreads_and_totals_are_muted(sport, market):
    res = _gate_rows(sport, market)
    assert res['rows']
    zero_signal = not (sport == 'nhl' and market == 'spread')
    for r in res['rows']:
        assert r['gap_pts'] >= 0 and r['books']            # quote/gap math still visible
        if zero_signal:
            assert r['actionable'] is False
            assert r['muted'] is True and r['muted_reason'] == 'no_calibrated_signal'
            assert 'alert' not in r
        else:
            assert r['muted'] is False and r['muted_reason'] is None
    if zero_signal:
        assert res['actionable'] == [] and res['alerts'] == []
    else:
        # NHL spreads keep their calibrated signal and can still alert
        assert any(r['actionable'] for r in res['rows'])
        assert res['alerts']


@pytest.mark.parametrize('sport', ['cbb', 'cfb', 'nfl', 'nba', 'nhl'])
def test_moneylines_stay_active_under_gate(sport):
    g = ls.Game(sport, 'G1', '2026-12-20T01:00Z', 'Home Team', 'Away Team', ['Home Team'], ['Away Team'], 'HOM', 'AWY')
    quotes = _gate_quotes('spread', -3.0)
    ml = []
    for q in quotes:
        ml.append(ls.Quote(q.book, sport, 'G1', 'moneyline', q.side, None, q.raw, q.price_label, q.fair))
    res = ls.analyze([g], ml, _gate_model(sport))
    home = [r for r in res['rows'] if r['side'] == 'home'][0]
    assert home['muted'] is False
    assert home['actionable'] is True and 'alert' in home


def test_gate_is_data_driven_from_calibration():
    cal = ls.load_calibration()
    for sport in ('cbb', 'cfb', 'nfl', 'nba'):
        assert ls.zero_signal_muted(cal, sport, 'spread') is True
        assert ls.zero_signal_muted(cal, sport, 'total') is True
    assert ls.zero_signal_muted(cal, 'nhl', 'total') is True
    assert ls.zero_signal_muted(cal, 'nhl', 'spread') is False
    assert ls.zero_signal_muted(cal, 'soccer', 'spread') is True   # default slope 0
    for sport in ('cbb', 'nhl', 'soccer'):
        assert ls.zero_signal_muted(cal, sport, 'moneyline') is False
    # a future re-fit that finds signal (slope > 0) re-enables the market
    refit = json.loads(json.dumps(cal))
    refit['markets']['spread']['sports']['cbb']['slope'] = 0.05
    assert ls.zero_signal_muted(refit, 'cbb', 'spread') is False
    # no calibration loaded -> legacy behaviour, nothing muted
    assert ls.zero_signal_muted(None, 'cbb', 'spread') is False

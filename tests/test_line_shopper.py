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
    assert p == pytest.approx(0.5, abs=1e-9) and 'approx' in src
    p_dog, _ = ls.model_prob(f, 'spread', 'home', +3.0)
    assert p_dog > 0.5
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


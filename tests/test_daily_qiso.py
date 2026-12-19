from datetime import date, datetime, timezone
import json

import numpy as np
import pandas as pd
import pytest

from qiso import quotes
from qiso.feeds import scoreboard
from qiso.score_model import match_probabilities, prepare_features
from settle_qiso import audit


def test_espn_parser_ignores_live_scores():
    competition = {
        'date': '2025-08-25T00:00:00Z', 'neutralSite': True,
        'competitors': [
            {'homeAway': 'away', 'team': {'id': '07'}, 'score': '2'},
            {'homeAway': 'home', 'team': {'id': '4'}, 'score': '2'},
        ],
    }
    events = [{'id': str(index), 'competitions': [competition],
               'status': {'type': {'name': status}}}
              for index, status in enumerate(['STATUS_FULL_TIME', 'STATUS_IN_PROGRESS', 'STATUS_SCHEDULED'])]
    result = scoreboard({'events': events}, 'soccer')
    assert list(result.event_id) == ['0', '2']
    assert result.iloc[0].date == '2025-08-24'
    assert result.iloc[0].away_team == '07'
    assert result.iloc[0].home_score == 2
    assert pd.isna(result.iloc[1].home_score)


def test_fixtures_cannot_update_same_day_rest_or_elo():
    history = pd.DataFrame([
        ('2025-09-01', 'nfl', 'A', 'B', 20, 21),
        ('2025-09-08', 'nfl', 'B', 'A', 14, 0),
    ], columns=['date', 'sport', 'home_team', 'away_team', 'home_score', 'away_score'])
    fixtures = history.iloc[[0]].assign(date='2025-09-08')
    output = prepare_features(history, fixtures)
    assert output.iloc[-1].home_rest_days == 7
    assert pd.isna(output.iloc[-1].home_win)


def test_draw_probability_and_valid_half_point_line():
    samples = np.array([[2, 1], [1, 1], [0, 2]])
    assert match_probabilities(samples, True).tolist() == [1 / 3] * 3
    assert match_probabilities(samples, False).tolist() == [.5, 0, .5]
    contract = {'selection': 'home_spread', 'settlement': 'full_game_half_point_spread', 'line': -0.5}
    assert quotes.probability({'samples': samples}, contract) == 1 / 3
    with pytest.raises(ValueError, match='half-point'):
        quotes.probability({'samples': samples}, {**contract, 'line': 0})


def test_quote_uses_best_offer_and_refuses_stale_prices(monkeypatch):
    now = datetime.now(timezone.utc).timestamp()
    book = {'asset_id': '123', 'timestamp': str(int(now * 1000)),
            'asks': [{'price': '.50', 'size': '8'}, {'price': '.49', 'size': '3'}]}
    monkeypatch.setattr(quotes, 'get_json', lambda url: book)
    contract = {'provider': 'polymarket', 'contract_id': '123'}
    assert quotes.get_offer(contract) == (.49, 3)
    book['timestamp'] = str(int(now) - 400)
    with pytest.raises(ValueError, match='stale'):
        quotes.get_offer(contract)


def test_kalshi_no_size_uses_yes_bid_depth(monkeypatch):
    market = {'ticker': 'ABC', 'status': 'active', 'no_ask_dollars': '.61',
              'yes_bid_dollars': '.39', 'yes_bid_size_fp': '12.5'}
    monkeypatch.setattr(quotes, 'get_json', lambda url: {'market': market})
    assert quotes.get_offer({'provider': 'kalshi', 'contract_id': 'ABC', 'side': 'no'}) == (.61, 12.5)


def test_settlement_uses_first_flagged_and_last_pregame_quote(tmp_path):
    reports = tmp_path / 'reports'
    reports.mkdir()
    key = {'sport': 'soccer', 'date': '2025-01-01', 'home_team': 'A', 'away_team': 'B', 'event_id': '1'}
    metadata = {'provider': 'kalshi', 'contract_id': 'ABC', 'side': 'yes',
                'selection': 'draw', 'settlement': 'full_game_draw',
                'start_utc': '2025-01-01T19:00:00+00:00'}
    first = {**key, **metadata, 'ask': .25, 'cost': .26, 'research_flag': True,
             'observed_utc': '2025-01-01T12:00:00+00:00'}
    later = {**first, 'ask': .30, 'research_flag': False, 'observed_utc': '2025-01-01T18:00:00+00:00'}
    late = {**first, 'ask': .75, 'observed_utc': '2025-01-01T19:00:00+00:00'}
    (reports / 'one.json').write_text(json.dumps({'markets': [first, later, late]}))
    pd.DataFrame([{**key, 'home_score': 1, 'away_score': 1}]).to_csv(tmp_path / 'soccer.csv', index=False)
    result = audit(reports, tmp_path, date(2025, 1, 2).isoformat())
    assert result['settled_contracts'] == 1
    assert result['simulated_flat_unit_roi'] == pytest.approx(1 / .26 - 1)
    assert result['contracts'][0]['last_observed_ask'] == .30


def test_tie_half_contract_quote_is_logged_without_flag_if_fees_unknown(monkeypatch):
    from settle_qiso import payout

    contract = {'selection': 'home_win_tie_half', 'settlement': 'full_game_home_win_draw_pays_half',
                'reviewed': True, 'fee_per_contract': None}
    forecast = {'sport': 'nfl', 'p_home': .6, 'p_draw': .1, 'p_away': .3}
    monkeypatch.setattr(quotes, 'get_offer', lambda contract: (.4, 100))
    row = quotes.evaluate(forecast, contract, {'log_loss': .4, 'baseline_log_loss': .6})
    assert row['p_model'] == pytest.approx(.65)
    assert row['edge_pp'] is None
    assert row['research_flag'] is False
    assert payout(contract, 20, 20) == .5

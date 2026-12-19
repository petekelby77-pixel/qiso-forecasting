"""Read-only market quotes for explicitly matched and reviewed contracts."""
import os
from datetime import datetime, timezone
from math import isclose, isfinite
from urllib.parse import quote, urlencode

from .feeds import get_json

POLY = 'https://clob.polymarket.com/book'
# external-api.kalshi.com now returns 403 ip_blocked; api.elections.kalshi.com is Kalshi's public market-data host.
KALSHI = os.environ.get('QISO_KALSHI_MARKETS_URL', 'https://api.elections.kalshi.com/trade-api/v2/markets')
SETTLEMENT = {
    'home_win': 'full_game_home_win_draw_loses',
    'away_win': 'full_game_away_win_draw_loses',
    'draw': 'full_game_draw',
    'home_win_tie_half': 'full_game_home_win_draw_pays_half',
    'away_win_tie_half': 'full_game_away_win_draw_pays_half',
    'home_spread': 'full_game_half_point_spread',
    'away_spread': 'full_game_half_point_spread',
    'over': 'full_game_half_point_total',
    'under': 'full_game_half_point_total',
}


def get_offer(contract):
    identifier = str(contract['contract_id'])
    provider = contract['provider']
    side = contract.get('side')
    if provider == 'polymarket':
        book = get_json(f'{POLY}?{urlencode({"token_id": identifier})}')
        if str(book['asset_id']) != identifier:
            raise ValueError('Polymarket returned a different token')
        timestamp = float(book['timestamp'])
        if timestamp > 1e12:
            timestamp /= 1000
        age = datetime.now(timezone.utc).timestamp() - timestamp
        if not -5 <= age <= 300:
            raise ValueError('Polymarket order book is stale')
        asks = [(float(order['price']), float(order['size'])) for order in book['asks']]
        price = min(price for price, _ in asks)
        return price, sum(size for ask, size in asks if ask == price)
    if provider == 'kalshi' and side in {'yes', 'no'}:
        path = quote(identifier, safe='')
        market = get_json(f'{KALSHI}/{path}')['market']
        if market['ticker'] != identifier or market['status'] not in {'active', 'open'}:
            raise ValueError('Kalshi market is inactive or the ticker differs')
        price = float(market[f'{side}_ask_dollars'])
        if side == 'yes':
            return price, float(market['yes_ask_size_fp'])
        if not isclose(price, 1 - float(market['yes_bid_dollars']), abs_tol=1e-6):
            raise ValueError('Kalshi NO ask disagrees with the complementary YES bid')
        return price, float(market['yes_bid_size_fp'])
    raise ValueError('Unsupported provider or Kalshi side')


def probability(forecast, contract):
    selection = contract['selection']
    if SETTLEMENT.get(selection) != contract['settlement'] or selection not in SETTLEMENT:
        raise ValueError('Contract settlement convention is unsupported')
    if selection == 'draw' and forecast['sport'] not in {'nfl', 'soccer'}:
        raise ValueError('Final-score draws are unsupported for this league')
    if selection in {'home_win_tie_half', 'away_win_tie_half'}:
        side = 'p_home' if selection == 'home_win_tie_half' else 'p_away'
        return forecast[side] + .5 * forecast['p_draw']
    if selection in {'home_win', 'away_win', 'draw'}:
        return forecast[{'home_win': 'p_home', 'away_win': 'p_away', 'draw': 'p_draw'}[selection]]
    line = float(contract['line'])
    if not isfinite(line) or line % 1 != .5:
        raise ValueError('Market lines must be in half-point increments to avoid pushes')
    home, away = forecast['samples'].T
    outcomes = {
        'home_spread': home - away + line > 0,
        'away_spread': away - home + line > 0,
        'over': home + away > line,
        'under': home + away < line,
    }
    return float(outcomes[selection].mean())


def evaluate(forecast, contract, validation):
    if contract.get('reviewed') is not True:
        raise ValueError('Verify the contract matchup, side and settlement before quoting')
    model_probability = probability(forecast, contract)
    ask, size = get_offer(contract)
    if not (isfinite(size) and size >= 1 and 0 < ask < 1):
        raise ValueError('No valid offer of at least one contract')
    fee_input = contract.get('fee_per_contract')
    if fee_input is None:
        return {'ask': ask, 'ask_size': size, 'p_model': model_probability, 'cost': None,
                'raw_gap_pp': 100 * (model_probability - ask), 'edge_pp': None,
                'research_flag': False, 'screen_reason': 'Fees have not been verified'}
    fee = float(fee_input)
    if not 0 <= fee < 1 - ask:
        raise ValueError('Invalid fees')
    cost = ask + fee
    edge = model_probability - cost
    return {
        'ask': ask, 'ask_size': size, 'fee_per_contract': fee, 'cost': cost,
        'p_model': model_probability, 'edge_pp': 100 * edge,
        'simulated_ev_per_dollar': edge / cost,
        'research_flag': (contract['selection'] in {'home_win', 'away_win', 'draw',
                                                     'home_win_tie_half', 'away_win_tie_half'}
                          and not forecast.get('score_probability_conflict', True)
                          and forecast.get('advanced_inputs_verified', False)
                          and edge >= .05
                          and validation['log_loss'] < validation['baseline_log_loss']),
    }

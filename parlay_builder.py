"""Parlay Builder with sportsbook rule checks & bad-data/unbettable leg validator.

Calculates exact combined American & decimal odds, implied win probability, and expected
payout before committing. Checks sportsbook max-leg caps, max-payout caps, same-game
opposing-side conflicts, quarantined leagues, missing/suspended odds, and outlier/typo
lines (such as a college football total > 75 like Boise State 76.5).
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional

from qiso.soccer_policy import is_sport_active

SPORTSBOOK_RULES: Dict[str, Dict[str, Any]] = {
    'DraftKings': {'max_legs': 12, 'max_payout': 1_000_000.0},
    'FanDuel': {'max_legs': 25, 'max_payout': 1_000_000.0},
    'BetMGM': {'max_legs': 16, 'max_payout': 500_000.0},
    'Caesars': {'max_legs': 20, 'max_payout': 1_000_000.0},
    'Kalshi': {'max_legs': 10, 'max_payout': 250_000.0},
}

TOTAL_BOUNDS: Dict[str, tuple] = {
    'NFL': (25.0, 70.0),
    'CFB': (25.0, 75.0),
    'NBA': (160.0, 270.0),
    'CBB': (95.0, 200.0),
    'NHL': (3.5, 9.5),
}


def american_to_decimal(odds: float) -> float:
    o = float(odds)
    if o > 0:
        return 1.0 + o / 100.0
    return 1.0 + 100.0 / (-o)


def decimal_to_american(dec: float) -> int:
    d = float(dec)
    if d >= 2.0:
        return int(round((d - 1.0) * 100.0))
    return int(round(-100.0 / (d - 1.0)))


def validate_leg(leg: Dict[str, Any]) -> List[str]:
    """Return plain-English warnings for any unbettable or suspect leg."""
    warnings: List[str] = []
    label = leg.get('pick') or leg.get('team') or leg.get('game') or 'Unknown leg'
    league = str(leg.get('league', '')).upper()
    odds = leg.get('odds')

    if odds is None or odds == 0:
        warnings.append(f"{label}: missing odds, cannot be priced.")
    else:
        o = float(odds)
        if o < -10000 or o > 10000 or (-100 < o < 100):
            warnings.append(f"{label}: extreme or invalid odds ({o:g}), possible data typo.")

    state = str(leg.get('game_state', 'pre')).lower()
    if state in ('in', 'live', 'post', 'final', 'suspended', 'closed'):
        warnings.append(f"{label}: game is {state} and cannot be added to a pregame parlay.")

    if league and not is_sport_active(league):
        warnings.append(f"{label}: {league} is currently quarantined from active picks.")

    market = str(leg.get('market', 'moneyline')).lower()
    line = leg.get('line')
    if market == 'total' and line is not None and league in TOTAL_BOUNDS:
        lo, hi = TOTAL_BOUNDS[league]
        lv = float(line)
        if lv < lo or lv > hi:
            warnings.append(
                f"{label}: {league} total of {lv:g} is outside normal bounds ({lo:g} to {hi:g}) — likely a data error."
            )
    return warnings


def build_parlay(
    legs: List[Dict[str, Any]],
    stake: float = 100.0,
    sportsbooks: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Build and validate a parlay, returning combined odds, payout, and book warnings."""
    stake_val = max(0.0, float(stake))
    books = sportsbooks or list(SPORTSBOOK_RULES.keys())
    leg_warnings: List[str] = []
    valid_decimals: List[float] = []

    # Check individual legs & same-game opposing-side conflicts
    seen_games: Dict[str, List[Dict[str, Any]]] = {}
    for leg in legs:
        w = validate_leg(leg)
        leg_warnings.extend(w)
        if leg.get('odds') is not None and float(leg['odds']) != 0 and (-100 >= float(leg['odds']) or float(leg['odds']) >= 100):
            valid_decimals.append(american_to_decimal(float(leg['odds'])))
        gkey = str(leg.get('event_id') or leg.get('game') or '').strip().lower()
        if gkey:
            seen_games.setdefault(gkey, []).append(leg)

    for gkey, glegs in seen_games.items():
        if len(glegs) > 1:
            markets = [str(x.get('market', 'moneyline')).lower() for x in glegs]
            picks = {str(x.get('pick', '')).lower() for x in glegs}
            if len(picks) > 1 and len(set(markets)) == 1:
                leg_warnings.append(f"Correlated or conflicting same-game legs detected on {glegs[0].get('game', gkey)}.")

    if valid_decimals:
        comb_dec = 1.0
        for d in valid_decimals:
            comb_dec *= d
        comb_dec = round(comb_dec, 4)
        comb_am = decimal_to_american(comb_dec)
        implied_prob = round(100.0 / comb_dec, 2)
        total_payout = round(stake_val * comb_dec, 2)
        net_profit = round(total_payout - stake_val, 2)
    else:
        comb_dec = 0.0
        comb_am = 0
        implied_prob = 0.0
        total_payout = 0.0
        net_profit = 0.0

    book_warnings: List[str] = []
    n_legs = len(legs)
    for b in books:
        rule = SPORTSBOOK_RULES.get(b)
        if not rule:
            continue
        if n_legs > rule['max_legs']:
            book_warnings.append(f"{b} caps parlays at {rule['max_legs']} legs (yours has {n_legs}).")
        if total_payout > rule['max_payout']:
            book_warnings.append(f"{b} caps payout at ${rule['max_payout']:,.0f} (projected ${total_payout:,.0f}).")

    all_warnings = leg_warnings + book_warnings
    pick_names = ", ".join(str(x.get('pick') or x.get('team') or 'leg') for x in legs[:5])
    if len(legs) > 5:
        pick_names += f", and {len(legs) - 5} more"

    if comb_dec > 0:
        sign = '+' if comb_am > 0 else ''
        spoken = (
            f"A {n_legs}-leg parlay with {pick_names} prices at {sign}{comb_am} "
            f"({implied_prob:.1f} percent implied). A ${stake_val:,.0f} stake pays ${total_payout:,.2f} total."
        )
    else:
        spoken = f"Could not price this {n_legs}-leg parlay because valid odds are missing."

    if all_warnings:
        spoken += " Warning: " + " ".join(all_warnings[:2])

    return {
        'n_legs': n_legs,
        'stake': stake_val,
        'combined_decimal_odds': comb_dec,
        'combined_american_odds': comb_am,
        'implied_win_pct': implied_prob,
        'expected_payout': total_payout,
        'expected_profit': net_profit,
        'leg_warnings': leg_warnings,
        'book_warnings': book_warnings,
        'warnings': all_warnings,
        'valid': len(leg_warnings) == 0 and comb_dec > 0,
        'spoken_summary': spoken,
        **_guardrail_fields(legs),
    }


def _guardrail_fields(legs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Kalshi Dec 26 combo expected-loss guardrail (paper/research). Additive fields only:
    existing keys, warnings and 'valid' are unchanged; guardrail warnings live in their own list."""
    try:
        from qiso.kalshi_gates import expected_loss_guardrail
        g = expected_loss_guardrail(legs)
    except Exception:
        return {}
    return {
        'expected_loss_guardrail': g,
        'expected_losses': g['expected_losses'],
        'within_expected_loss_cap': g['within_expected_loss_cap'],
        'max_legs_soft_cap': g['max_legs_soft_cap'],
        'leg_deltas': g['leg_deltas'],
        'guardrail_warnings': g['warnings'],
    }

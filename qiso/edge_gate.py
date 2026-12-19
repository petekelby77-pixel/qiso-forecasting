"""Conditional market-adjusted edge gate for CBB & CFB (and general pick weighting).

Audit findings (data/ledger/prospective.db + pregame DraftKings moneylines):
  - CBB (NCAAB, n=686): raw 71.4% win rate trails always-favorite (72.7%). Heavy favorites
    (odds <= -400, n=269) win 90.7% vs 89.2% market-implied and lose -1.9% flat ROI (-5.03u).
    Underdogs (n=119) won 46.2% vs 39.2% implied (+15.1% ROI), though sample is modest.
  - CFB (n=89): raw 71.9% trails always-favorite (78.7%). Brier trails market (+0.0236).
    Heavy favorites (odds <= -400) return only +1.2% ROI with high upset tail risk.

This gate prevents QISO from blindly boosting heavy favorites (-400 / -800) and only
applies a positive weight boost where a genuine market-adjusted probability edge holds.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Dict, Optional

import pandas as pd


@dataclass(frozen=True)
class EdgeGateConfig:
    min_model_edge: float = 0.03          # model_prob - market_novig >= +3.0%
    max_fav_implied_prob: float = 0.80    # do not boost favorites implied > 80% (~ -400)
    heavy_fav_odds_cap: float = -400.0    # American odds <= -400 treated as heavy favorite
    edge_boost: float = 0.15              # modest boost when edge gate passes
    heavy_fav_penalty: float = 0.25       # down-weight heavy favorites with no market edge
    college_sports: tuple = ('cbb', 'ncaab', 'cfb')


@dataclass(frozen=True)
class GateResult:
    passed: bool
    weight_multiplier: float
    reason: str
    is_heavy_favorite: bool
    edge: Optional[float]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def evaluate_pick_gate(
    sport: str,
    model_prob: Optional[float],
    market_novig: Optional[float],
    pick_odds: Optional[float] = None,
    config: EdgeGateConfig = EdgeGateConfig(),
) -> GateResult:
    sp = (sport or '').lower()
    is_college = sp in config.college_sports

    has_mkt = market_novig is not None and not pd.isna(market_novig)
    has_mod = model_prob is not None and not pd.isna(model_prob)
    edge = round(float(model_prob) - float(market_novig), 4) if (has_mkt and has_mod) else None

    heavy_by_odds = (
        pick_odds is not None and not pd.isna(pick_odds) and float(pick_odds) <= config.heavy_fav_odds_cap
    )
    heavy_by_prob = has_mkt and float(market_novig) > config.max_fav_implied_prob
    is_heavy = bool(heavy_by_odds or heavy_by_prob)

    if not has_mkt or edge is None:
        return GateResult(
            passed=False,
            weight_multiplier=1.0,
            reason='no_market_line',
            is_heavy_favorite=is_heavy,
            edge=None,
        )

    if is_heavy:
        mult = round(1.0 - config.heavy_fav_penalty, 4) if is_college else 1.0
        return GateResult(
            passed=False,
            weight_multiplier=mult,
            reason='heavy_favorite_capped',
            is_heavy_favorite=True,
            edge=edge,
        )

    if edge >= config.min_model_edge:
        mult = round(1.0 + config.edge_boost, 4) if is_college else round(1.0 + config.edge_boost * 0.5, 4)
        return GateResult(
            passed=True,
            weight_multiplier=mult,
            reason='market_edge_passed',
            is_heavy_favorite=False,
            edge=edge,
        )

    return GateResult(
        passed=False,
        weight_multiplier=0.95 if is_college else 1.0,
        reason='insufficient_edge',
        is_heavy_favorite=False,
        edge=edge,
    )

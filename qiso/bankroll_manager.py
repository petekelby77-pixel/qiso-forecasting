"""Confidence- and edge-aware Bankroll Manager for QISO picks.

Replaces flat staking with fractional Kelly sizing scaled by confidence tier, subject to:
  - Hard per-game cap (max_bet_pct, default 5.0% of current bankroll)
  - Tighter heavy-favorite cap (heavy_fav_max_pct, default 1.5% when odds <= -400) so an
    upset on a -800 favorite cannot blow up the bankroll
  - Coin-flip / no-edge skip threshold (min_edge, default +2.0% over market no-vig)
  - Structured JSONL logging of every sizing decision (bet or skip) to
    logs/bankroll_bets.jsonl.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LOG_PATH = ROOT / 'logs/bankroll_bets.jsonl'

CONFIDENCE_SCALE = {
    'high': 1.0,
    'a': 1.0,
    'med': 0.75,
    'medium': 0.75,
    'b': 0.70,
    'low': 0.40,
    'c': 0.40,
}


@dataclass(frozen=True)
class BankrollConfig:
    starting_bankroll: float = 1000.0
    max_bet_pct: float = 0.05            # 5% max per game
    min_edge: float = 0.02               # skip games with edge < +2.0%
    min_win_prob_fav: float = 0.52       # coin-flip skip threshold for favorites
    kelly_fraction: float = 0.25         # quarter-Kelly for variance control
    heavy_fav_odds_cap: float = -400.0   # American odds <= -400 get tighter cap
    heavy_fav_max_pct: float = 0.015     # max 1.5% on heavy favorites
    min_stake_dollars: float = 5.0       # skip tiny dust bets


@dataclass(frozen=True)
class BetDecision:
    timestamp: str
    game: str
    pick: str
    confidence: str
    odds: Optional[float]
    model_prob: Optional[float]
    market_prob: Optional[float]
    edge: Optional[float]
    stake: float
    pct_of_bankroll: float
    bankroll_before: float
    action: str       # 'bet' | 'skip'
    reason: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def american_to_decimal_net(odds: float) -> float:
    """Net profit per 1 unit risked (Kelly b parameter)."""
    o = float(odds)
    if o > 0:
        return o / 100.0
    return 100.0 / (-o)


def kelly_fraction_raw(model_prob: float, odds: float) -> float:
    """Full Kelly fraction f* = (b*p - q) / b, floored at 0."""
    b = american_to_decimal_net(odds)
    p = float(model_prob)
    q = 1.0 - p
    if b <= 0:
        return 0.0
    return max(0.0, (b * p - q) / b)


class BankrollManager:
    def __init__(
        self,
        config: BankrollConfig = BankrollConfig(),
        log_path: Optional[Path] = DEFAULT_LOG_PATH,
        current_bankroll: Optional[float] = None,
    ):
        self.config = config
        self.bankroll = float(config.starting_bankroll if current_bankroll is None else current_bankroll)
        self.log_path = Path(log_path) if log_path is not None else None

    def size_bet(
        self,
        game: str,
        pick: str,
        model_prob: Optional[float],
        market_prob: Optional[float],
        odds: Optional[float],
        confidence: str = 'Med',
        log: bool = False,
        timestamp: Optional[str] = None,
    ) -> BetDecision:
        ts = timestamp or datetime.now(timezone.utc).isoformat()
        conf_key = (confidence or 'med').strip().lower()
        conf_mult = CONFIDENCE_SCALE.get(conf_key, 0.5)
        br = round(self.bankroll, 2)

        if br <= 0:
            dec = BetDecision(ts, game, pick, confidence, odds, model_prob, market_prob, None, 0.0, 0.0, br, 'skip', 'bankroll_depleted')
            return self._maybe_log(dec, log)

        if model_prob is None or market_prob is None or odds is None or float(odds) == 0:
            dec = BetDecision(ts, game, pick, confidence, odds, model_prob, market_prob, None, 0.0, 0.0, br, 'skip', 'missing_price_or_prob')
            return self._maybe_log(dec, log)

        p = float(model_prob)
        mp = float(market_prob)
        o = float(odds)
        edge = round(p - mp, 4)

        if edge < self.config.min_edge:
            dec = BetDecision(ts, game, pick, confidence, o, round(p, 4), round(mp, 4), edge, 0.0, 0.0, br, 'skip', 'edge_below_threshold')
            return self._maybe_log(dec, log)

        if o < 0 and p < self.config.min_win_prob_fav:
            dec = BetDecision(ts, game, pick, confidence, o, round(p, 4), round(mp, 4), edge, 0.0, 0.0, br, 'skip', 'coin_flip_skip')
            return self._maybe_log(dec, log)

        full_k = kelly_fraction_raw(p, o)
        if full_k <= 0:
            dec = BetDecision(ts, game, pick, confidence, o, round(p, 4), round(mp, 4), edge, 0.0, 0.0, br, 'skip', 'non_positive_kelly')
            return self._maybe_log(dec, log)

        pct = full_k * self.config.kelly_fraction * conf_mult
        cap = self.config.heavy_fav_max_pct if o <= self.config.heavy_fav_odds_cap else self.config.max_bet_pct
        reason = 'heavy_fav_capped' if (o <= self.config.heavy_fav_odds_cap and pct > cap) else ('max_bet_capped' if pct > cap else 'fractional_kelly')
        pct = min(pct, cap)
        stake = round(br * pct, 2)

        if stake < self.config.min_stake_dollars:
            dec = BetDecision(ts, game, pick, confidence, o, round(p, 4), round(mp, 4), edge, 0.0, 0.0, br, 'skip', 'below_min_stake')
            return self._maybe_log(dec, log)

        dec = BetDecision(
            timestamp=ts,
            game=game,
            pick=pick,
            confidence=confidence,
            odds=o,
            model_prob=round(p, 4),
            market_prob=round(mp, 4),
            edge=edge,
            stake=stake,
            pct_of_bankroll=round(stake / br, 4),
            bankroll_before=br,
            action='bet',
            reason=reason,
        )
        return self._maybe_log(dec, log)

    def _maybe_log(self, decision: BetDecision, log: bool) -> BetDecision:
        if log and self.log_path is not None:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open('a', encoding='utf-8') as f:
                f.write(json.dumps(decision.to_dict()) + '\n')
        return decision

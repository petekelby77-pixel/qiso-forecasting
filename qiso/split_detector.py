"""Kalshi vs. DraftKings Split Detector (>= 2.0 percentage points) + pick weighting.

Compares DraftKings market prices (via ESPN / market_latest.csv: moneylines no-vig fair %,
spreads, totals) against Kalshi public API contract prices (winner mid %, spread/total
contract mid %). Flags any game where |kalshi_pct - dk_pct| >= threshold_pts (default 2.0).

Pure offline functions work without network access; live Kalshi fetching fails gracefully
so existing pipelines remain backward-compatible when external feeds are unavailable.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlencode

import pandas as pd

from qiso.feeds import get_json
from qiso.quotes import KALSHI

EVENTS_URL = KALSHI.rsplit('/markets', 1)[0] + '/events'
SERIES_BY_MARKET = {
    'moneyline': {
        'nfl': 'KXNFLGAME',
        'nba': 'KXNBAGAME',
        'cfb': 'KXNCAAFGAME',
        'cbb': 'KXNCAAMBGAME',
        'nhl': 'KXNHLGAME',
    },
    'spread': {
        'nfl': 'KXNFLSPREAD',
        'nba': 'KXNBASPREAD',
        'cfb': 'KXNCAAFSPREAD',
        'cbb': 'KXNCAAMBSPREAD',
    },
    'total': {
        'nfl': 'KXNFLTOTAL',
        'nba': 'KXNBATOTAL',
        'cfb': 'KXNCAAFTOTAL',
        'cbb': 'KXNCAAMBTOTAL',
    },
}


@dataclass(frozen=True)
class SplitConfig:
    threshold_pts: float = 2.0
    weight_boost: float = 0.25
    per_extra_pt_boost: float = 0.03
    max_boost: float = 0.50


@dataclass(frozen=True)
class SplitRecord:
    sport: str
    event_id: str
    market_type: str  # 'moneyline' | 'spread' | 'total'
    side: str         # 'home' | 'away' | 'over' | 'under'
    dk_price_pct: float
    kalshi_price_pct: float
    gap_pts: float          # kalshi_price_pct - dk_price_pct
    abs_gap_pts: float
    lean_direction: str     # e.g. 'kalshi_higher_home' | 'dk_higher_home' | 'aligned'
    kalshi_ticker: str
    flagged: bool
    line_value: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def american_to_implied(odds: Any) -> Optional[float]:
    if odds is None or pd.isna(odds):
        return None
    o = float(odds)
    if o == 0:
        return None
    return 100.0 / (o + 100.0) if o > 0 else -o / (-o + 100.0)


def novig_two_way(odds_a: Any, odds_b: Any) -> Optional[Tuple[float, float]]:
    ia, ib = american_to_implied(odds_a), american_to_implied(odds_b)
    if ia is None or ib is None or (ia + ib) <= 0:
        return None
    s = ia + ib
    return ia / s, ib / s


def kalshi_mid_prob(yes_bid: Any = None, yes_ask: Any = None, mid: Any = None) -> Optional[float]:
    """Return Kalshi YES probability in [0, 1] from mid, or midpoint of bid/ask, or ask fallback."""
    if mid is not None and not pd.isna(mid):
        v = float(mid)
        return v / 100.0 if v > 1.0 else v
    b = None if yes_bid is None or pd.isna(yes_bid) else float(yes_bid)
    a = None if yes_ask is None or pd.isna(yes_ask) else float(yes_ask)
    if b is not None and b > 1.0:
        b /= 100.0
    if a is not None and a > 1.0:
        a /= 100.0
    if b is not None and a is not None and b > 0 and a > 0:
        return 0.5 * (b + a)
    if a is not None and a > 0:
        return a
    if b is not None and b > 0:
        return b
    return None


def _lean_label(side: str, gap_pts: float, threshold_pts: float) -> str:
    if abs(gap_pts) < threshold_pts:
        return 'aligned'
    return f'kalshi_higher_{side}' if gap_pts > 0 else f'dk_higher_{side}'


def compare_single_market(
    sport: str,
    event_id: str,
    market_type: str,
    side: str,
    dk_prob: Optional[float],
    kalshi_prob: Optional[float],
    kalshi_ticker: str = '',
    threshold_pts: float = 2.0,
    line_value: Optional[float] = None,
) -> Optional[SplitRecord]:
    if dk_prob is None or kalshi_prob is None:
        return None
    dk_pct = round(float(dk_prob) * 100.0, 2)
    k_pct = round(float(kalshi_prob) * 100.0, 2)
    gap = round(k_pct - dk_pct, 2)
    abs_gap = round(abs(gap), 2)
    flagged = abs_gap >= float(threshold_pts)
    return SplitRecord(
        sport=str(sport),
        event_id=str(event_id),
        market_type=market_type,
        side=side,
        dk_price_pct=dk_pct,
        kalshi_price_pct=k_pct,
        gap_pts=gap,
        abs_gap_pts=abs_gap,
        lean_direction=_lean_label(side, gap, threshold_pts),
        kalshi_ticker=str(kalshi_ticker or ''),
        flagged=flagged,
        line_value=line_value,
    )


def detect_splits(
    market_rows: Dict[Tuple[str, str], Dict[str, Any]],
    kalshi_quotes: Dict[Tuple[str, str, str, str], Dict[str, Any]],
    threshold_pts: float = 2.0,
) -> List[SplitRecord]:
    """Compare DK lines against Kalshi quotes across moneyline, spread, and total markets.

    market_rows: keyed by (sport, event_id) with DraftKings/ESPN columns:
        ml_home, ml_away, spread_home, spread_home_odds, spread_away_odds,
        total, total_over_odds, total_under_odds.
    kalshi_quotes: keyed by (sport, event_id, market_type, side) with
        yes_bid, yes_ask (or mid), ticker, and optional line_value.
    """
    records: List[SplitRecord] = []
    for (sport, event_id), m in market_rows.items():
        # 1. Moneyline (no-vig fair %)
        nv_ml = novig_two_way(m.get('ml_home'), m.get('ml_away'))
        if nv_ml is not None:
            for side, dk_p in (('home', nv_ml[0]), ('away', nv_ml[1])):
                q = kalshi_quotes.get((sport, str(event_id), 'moneyline', side))
                if q:
                    kp = kalshi_mid_prob(q.get('yes_bid'), q.get('yes_ask'), q.get('mid'))
                    rec = compare_single_market(
                        sport, event_id, 'moneyline', side, dk_p, kp,
                        kalshi_ticker=q.get('ticker', ''), threshold_pts=threshold_pts,
                    )
                    if rec:
                        records.append(rec)
        # 2. Spread (no-vig fair % on matching spread contract)
        nv_sp = novig_two_way(m.get('spread_home_odds'), m.get('spread_away_odds'))
        if nv_sp is not None:
            for side, dk_p in (('home', nv_sp[0]), ('away', nv_sp[1])):
                q = kalshi_quotes.get((sport, str(event_id), 'spread', side))
                if q:
                    kp = kalshi_mid_prob(q.get('yes_bid'), q.get('yes_ask'), q.get('mid'))
                    rec = compare_single_market(
                        sport, event_id, 'spread', side, dk_p, kp,
                        kalshi_ticker=q.get('ticker', ''), threshold_pts=threshold_pts,
                        line_value=q.get('line_value', m.get('spread_home')),
                    )
                    if rec:
                        records.append(rec)
        # 3. Total (no-vig fair % on matching over/under contract)
        nv_tot = novig_two_way(m.get('total_over_odds'), m.get('total_under_odds'))
        if nv_tot is not None:
            for side, dk_p in (('over', nv_tot[0]), ('under', nv_tot[1])):
                q = kalshi_quotes.get((sport, str(event_id), 'total', side))
                if q:
                    kp = kalshi_mid_prob(q.get('yes_bid'), q.get('yes_ask'), q.get('mid'))
                    rec = compare_single_market(
                        sport, event_id, 'total', side, dk_p, kp,
                        kalshi_ticker=q.get('ticker', ''), threshold_pts=threshold_pts,
                        line_value=q.get('line_value', m.get('total')),
                    )
                    if rec:
                        records.append(rec)
    return records


def best_split_by_event(records: Iterable[SplitRecord]) -> Dict[Tuple[str, str], SplitRecord]:
    """Return the highest |gap_pts| SplitRecord per (sport, event_id)."""
    best: Dict[Tuple[str, str], SplitRecord] = {}
    for rec in records:
        key = (rec.sport, str(rec.event_id))
        cur = best.get(key)
        if cur is None or rec.abs_gap_pts > cur.abs_gap_pts:
            best[key] = rec
    return best


def split_weight_multiplier(split_rec: Optional[SplitRecord], config: SplitConfig = SplitConfig()) -> float:
    """Compute configurable pick-weight multiplier for a game's split record."""
    if split_rec is None or not split_rec.flagged:
        return 1.0
    extra = max(0.0, split_rec.abs_gap_pts - config.threshold_pts) * config.per_extra_pt_boost
    boost = min(config.max_boost, config.weight_boost + extra)
    return round(1.0 + boost, 4)


def quotes_from_kalshi_asks_csv(csv_path) -> Dict[Tuple[str, str, str, str], Dict[str, Any]]:
    """Build moneyline Kalshi quote dict from kalshi_asks-<as_of>.csv (offline-safe)."""
    out: Dict[Tuple[str, str, str, str], Dict[str, Any]] = {}
    try:
        df = pd.read_csv(csv_path, dtype={'event_id': str})
    except Exception:
        return out
    for r in df.to_dict('records'):
        sel = str(r.get('selection', ''))
        if sel not in ('home_win', 'away_win'):
            continue
        side = 'home' if sel == 'home_win' else 'away'
        out[(str(r['sport']), str(r['event_id']), 'moneyline', side)] = {
            'yes_bid': r.get('yes_bid'),
            'yes_ask': r.get('yes_ask'),
            'ticker': r.get('ticker', ''),
        }
    return out


def fetch_kalshi_events(series_ticker: str, fetch_fn: Callable[[str], Dict[str, Any]] = get_json) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    cursor = None
    for _ in range(10):
        q = {'series_ticker': series_ticker, 'status': 'open', 'with_nested_markets': 'true', 'limit': 200}
        if cursor:
            q['cursor'] = cursor
        page = fetch_fn(f'{EVENTS_URL}?{urlencode(q)}')
        events.extend(page.get('events', []))
        cursor = page.get('cursor')
        if not cursor:
            break
    return events

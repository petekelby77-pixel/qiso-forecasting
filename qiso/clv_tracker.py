"""Closing Line Value (CLV) Tracker for QISO picks.

Records pick-time lines (pick_ml, pick_spread, pick_total, pick_no_vig_prob) and
closing lines right before kickoff (close_ml, close_spread, close_total, close_no_vig_prob)
in SQLite (data/ledger/clv.sqlite), computes exact CLV in percentage points and
spread/total points, and produces a summary report showing whether picks beat the close.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

from qiso.split_detector import novig_two_way

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CLV_DB = ROOT / 'data/ledger/clv.sqlite'

SCHEMA = """
CREATE TABLE IF NOT EXISTS clv_records (
    sport TEXT NOT NULL,
    event_id TEXT NOT NULL,
    market_type TEXT NOT NULL,
    selection TEXT NOT NULL,
    pick_time_utc TEXT NOT NULL,
    pick_ml REAL,
    pick_opp_ml REAL,
    pick_spread REAL,
    pick_total REAL,
    pick_no_vig_prob REAL,
    close_time_utc TEXT,
    close_ml REAL,
    close_opp_ml REAL,
    close_spread REAL,
    close_total REAL,
    close_no_vig_prob REAL,
    clv_prob_pts REAL,
    clv_spread_pts REAL,
    clv_total_pts REAL,
    PRIMARY KEY (sport, event_id, market_type, selection)
);
"""


def compute_clv(
    market_type: str,
    selection: str,
    pick_no_vig_prob: Optional[float] = None,
    close_no_vig_prob: Optional[float] = None,
    pick_spread: Optional[float] = None,
    close_spread: Optional[float] = None,
    pick_total: Optional[float] = None,
    close_total: Optional[float] = None,
) -> Dict[str, Optional[float]]:
    """Compute exact CLV (positive = beat the closing line)."""
    clv_prob = None
    if pick_no_vig_prob is not None and close_no_vig_prob is not None:
        clv_prob = round((float(close_no_vig_prob) - float(pick_no_vig_prob)) * 100.0, 3)

    clv_spread = None
    if market_type == 'spread' and pick_spread is not None and close_spread is not None:
        clv_spread = round(float(pick_spread) - float(close_spread), 3)

    clv_total = None
    if market_type == 'total' and pick_total is not None and close_total is not None:
        sel = (selection or '').lower()
        if sel == 'over':
            clv_total = round(float(close_total) - float(pick_total), 3)
        elif sel == 'under':
            clv_total = round(float(pick_total) - float(close_total), 3)

    return {
        'clv_prob_pts': clv_prob,
        'clv_spread_pts': clv_spread,
        'clv_total_pts': clv_total,
    }


class CLVTracker:
    def __init__(self, db_path: Path = DEFAULT_CLV_DB):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(str(self.db_path))
        self.con.row_factory = sqlite3.Row
        self.con.executescript(SCHEMA)
        self.con.commit()

    def close(self) -> None:
        self.con.close()

    def record_pick(
        self,
        sport: str,
        event_id: str,
        market_type: str,
        selection: str,
        pick_ml: Optional[float] = None,
        pick_opp_ml: Optional[float] = None,
        pick_spread: Optional[float] = None,
        pick_total: Optional[float] = None,
        pick_no_vig_prob: Optional[float] = None,
        pick_time_utc: Optional[str] = None,
    ) -> None:
        ts = pick_time_utc or datetime.now(timezone.utc).isoformat()
        if pick_no_vig_prob is None and pick_ml is not None and pick_opp_ml is not None:
            nv = novig_two_way(pick_ml, pick_opp_ml)
            if nv is not None:
                pick_no_vig_prob = round(nv[0], 6)
        self.con.execute(
            """INSERT OR IGNORE INTO clv_records
               (sport, event_id, market_type, selection, pick_time_utc,
                pick_ml, pick_opp_ml, pick_spread, pick_total, pick_no_vig_prob)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (sport, str(event_id), market_type, selection, ts,
             pick_ml, pick_opp_ml, pick_spread, pick_total, pick_no_vig_prob),
        )
        self.con.commit()

    def record_close(
        self,
        sport: str,
        event_id: str,
        market_type: str,
        selection: str,
        close_ml: Optional[float] = None,
        close_opp_ml: Optional[float] = None,
        close_spread: Optional[float] = None,
        close_total: Optional[float] = None,
        close_no_vig_prob: Optional[float] = None,
        close_time_utc: Optional[str] = None,
    ) -> Optional[Dict[str, Optional[float]]]:
        ts = close_time_utc or datetime.now(timezone.utc).isoformat()
        row = self.con.execute(
            "SELECT * FROM clv_records WHERE sport=? AND event_id=? AND market_type=? AND selection=?",
            (sport, str(event_id), market_type, selection),
        ).fetchone()
        if row is None:
            return None
        if close_no_vig_prob is None and close_ml is not None and close_opp_ml is not None:
            nv = novig_two_way(close_ml, close_opp_ml)
            if nv is not None:
                close_no_vig_prob = round(nv[0], 6)
        clv = compute_clv(
            market_type=market_type,
            selection=selection,
            pick_no_vig_prob=row['pick_no_vig_prob'],
            close_no_vig_prob=close_no_vig_prob,
            pick_spread=row['pick_spread'],
            close_spread=close_spread,
            pick_total=row['pick_total'],
            close_total=close_total,
        )
        self.con.execute(
            """UPDATE clv_records
               SET close_time_utc=?, close_ml=?, close_opp_ml=?, close_spread=?,
                   close_total=?, close_no_vig_prob=?, clv_prob_pts=?,
                   clv_spread_pts=?, clv_total_pts=?
               WHERE sport=? AND event_id=? AND market_type=? AND selection=?""",
            (ts, close_ml, close_opp_ml, close_spread, close_total, close_no_vig_prob,
             clv['clv_prob_pts'], clv['clv_spread_pts'], clv['clv_total_pts'],
             sport, str(event_id), market_type, selection),
        )
        self.con.commit()
        return clv

    def summary(self) -> Dict[str, Any]:
        rows = [dict(r) for r in self.con.execute("SELECT * FROM clv_records").fetchall()]
        closed = [r for r in rows if r['close_time_utc'] is not None]

        def _agg(subset: List[Dict[str, Any]]) -> Dict[str, Any]:
            probs = [r['clv_prob_pts'] for r in subset if r['clv_prob_pts'] is not None]
            spreads = [r['clv_spread_pts'] for r in subset if r['clv_spread_pts'] is not None]
            totals = [r['clv_total_pts'] for r in subset if r['clv_total_pts'] is not None]
            beat_prob = sum(1 for v in probs if v > 0)
            return {
                'n_closed': len(subset),
                'n_prob': len(probs),
                'mean_clv_prob_pts': round(float(np.mean(probs)), 3) if probs else None,
                'median_clv_prob_pts': round(float(np.median(probs)), 3) if probs else None,
                'pct_beat_close_prob': round(beat_prob / len(probs), 4) if probs else None,
                'n_spread': len(spreads),
                'mean_clv_spread_pts': round(float(np.mean(spreads)), 3) if spreads else None,
                'n_total': len(totals),
                'mean_clv_total_pts': round(float(np.mean(totals)), 3) if totals else None,
            }

        by_sport = {sp: _agg([r for r in closed if r['sport'] == sp]) for sp in sorted({r['sport'] for r in closed})}
        by_market = {mt: _agg([r for r in closed if r['market_type'] == mt]) for mt in sorted({r['market_type'] for r in closed})}

        return {
            'generated_at_utc': datetime.now(timezone.utc).isoformat(),
            'total_recorded': len(rows),
            'total_closed': len(closed),
            'overall': _agg(closed),
            'by_sport': by_sport,
            'by_market': by_market,
        }

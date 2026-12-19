"""Deep Market-Adjusted Edge Audit for CBB (NCAAB) & CFB.

Evaluates settled QISO ledger predictions against pregame DraftKings moneylines:
  - Raw win rate vs always-pick-favorite and home-win rate
  - Flat-bet ROI & Brier score (QISO vs Market)
  - Heavy favorites (<= -400, <= -800) vs moderate favorites vs underdogs
  - Chronological out-of-sample walk-forward check (first 60% train, last 40% test)
  - Before/after metrics with the conditional market-edge gate (qiso/edge_gate.py)

Writes reports/daily/audits/cbb_cfb_edge_audit.json.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

from qiso.edge_gate import EdgeGateConfig, evaluate_pick_gate
from qiso.split_detector import american_to_implied

ROOT = Path(__file__).resolve().parent


def _flat_profit(odds: float, won: bool) -> float:
    if not won:
        return -1.0
    return odds / 100.0 if odds > 0 else 100.0 / (-odds)


def run_audit(
    db_path: Path = ROOT / 'data/ledger/prospective.db',
    picks_dir: Path = ROOT / 'reports/daily/picks',
    out_path: Path = ROOT / 'reports/daily/audits/cbb_cfb_edge_audit.json',
) -> Dict[str, Any]:
    con = sqlite3.connect(f'file:{Path(db_path).resolve()}?mode=ro', uri=True)
    try:
        rows = con.execute(
            "SELECT f.sport, f.event, f.start, f.p, f.baseline, s.outcome "
            "FROM forecasts f JOIN settlements s USING(sport, event) "
            "WHERE f.sport IN ('NCAAB', 'CFB') ORDER BY f.start, f.event"
        ).fetchall()
    finally:
        con.close()

    pick_mls = {}
    for p in sorted(Path(picks_dir).glob('picks-2026-*.csv')):
        df = pd.read_csv(p, dtype={'event_id': str})
        if df.empty or 'market_ml_home' not in df.columns:
            continue
        for rec in df.to_dict('records'):
            sp = 'NCAAB' if rec['sport'] == 'cbb' else str(rec['sport']).upper()
            if sp in ('NCAAB', 'CFB') and pd.notna(rec.get('market_ml_home')) and pd.notna(rec.get('market_ml_away')):
                pick_mls[(sp, str(rec['event_id']))] = (float(rec['market_ml_home']), float(rec['market_ml_away']))

    cfg = EdgeGateConfig()
    report: Dict[str, Any] = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'gate_criteria': {
            'min_model_edge': cfg.min_model_edge,
            'max_fav_implied_prob': cfg.max_fav_implied_prob,
            'heavy_fav_odds_cap': cfg.heavy_fav_odds_cap,
            'heavy_fav_penalty': cfg.heavy_fav_penalty,
            'edge_boost': cfg.edge_boost,
        },
        'sports': {},
    }

    for sp in ('NCAAB', 'CFB'):
        sub_rows = []
        for sport, ev, st, p_s, b_s, out in rows:
            if sport != sp or not b_s:
                continue
            ml = pick_mls.get((sp, str(ev)))
            if not ml:
                continue
            b = json.loads(b_s)
            ih, ia = american_to_implied(ml[0]), american_to_implied(ml[1])
            mh = ih / (ih + ia)
            pick_home = b[0] >= b[2]
            pick_prob = b[0] if pick_home else b[2]
            mkt_prob = mh if pick_home else (1.0 - mh)
            pick_odds = ml[0] if pick_home else ml[1]
            home_won = 1 if int(out) == 0 else 0
            won = bool((pick_home and home_won == 1) or (not pick_home and home_won == 0))
            fav_home = mh >= 0.5
            fav_won = bool((fav_home and home_won == 1) or (not fav_home and home_won == 0))
            gate = evaluate_pick_gate(sp, pick_prob, mkt_prob, pick_odds, cfg)
            sub_rows.append({
                'event': str(ev), 'start': st, 'home_won': home_won,
                'b_home': b[0], 'mkt_home': mh, 'pick_prob': pick_prob, 'mkt_prob': mkt_prob,
                'pick_odds': pick_odds, 'won': won, 'is_fav': (pick_home == fav_home),
                'fav_won': fav_won, 'profit': _flat_profit(pick_odds, won),
                'gate_passed': gate.passed, 'gate_reason': gate.reason,
            })

        df = pd.DataFrame(sub_rows)
        if df.empty:
            continue

        def _metrics(d: pd.DataFrame) -> Dict[str, Any]:
            if d.empty:
                return {'n': 0}
            return {
                'n': int(len(d)),
                'wins': int(d.won.sum()),
                'losses': int((~d.won).sum()),
                'win_pct': round(100.0 * float(d.won.mean()), 2),
                'market_implied_pct': round(100.0 * float(d.mkt_prob.mean()), 2),
                'always_fav_pct': round(100.0 * float(d.fav_won.mean()), 2),
                'flat_units': round(float(d.profit.sum()), 2),
                'flat_roi_pct': round(100.0 * float(d.profit.mean()), 2),
                'brier_model': round(float(np.mean((d.b_home - d.home_won) ** 2)), 4),
                'brier_market': round(float(np.mean((d.mkt_home - d.home_won) ** 2)), 4),
            }

        split_idx = int(len(df) * 0.6)
        oos = df.iloc[split_idx:]
        report['sports'][sp] = {
            'before_all_picks': _metrics(df),
            'after_edge_gate_only': _metrics(df[df.gate_passed]),
            'oos_last_40pct_before': _metrics(oos),
            'oos_last_40pct_after_gate': _metrics(oos[oos.gate_passed]),
            'buckets': {
                'heavy_fav_le_400': _metrics(df[df.is_fav & (df.pick_odds <= -400)]),
                'heavy_fav_le_800': _metrics(df[df.is_fav & (df.pick_odds <= -800)]),
                'moderate_fav': _metrics(df[df.is_fav & (df.pick_odds > -400)]),
                'underdogs': _metrics(df[~df.is_fav]),
            },
            'verdict': (
                f"{sp} raw win rate ({100*df.won.mean():.1f}%) trails always-pick-favorite ({100*df.fav_won.mean():.1f}%) "
                f"and market Brier ({np.mean((df.mkt_home-df.home_won)**2):.4f} vs {np.mean((df.b_home-df.home_won)**2):.4f}). "
                f"Heavy favorites (<= -400) are down-weighted; only moderate-odds positive-edge picks pass the gate."
            ),
        }

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(json.dumps(report, indent=2), encoding='utf-8')
    return report


if __name__ == '__main__':
    print(json.dumps(run_audit(), indent=2))

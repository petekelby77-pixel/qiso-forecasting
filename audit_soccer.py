"""Soccer / EPL Diagnosis & Quarantine Audit Runner.

Writes reports/daily/audits/soccer_audit.json documenting why soccer is quarantined
from active picks (paper-only).
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

import numpy as np

from qiso.soccer_policy import load_soccer_policy

ROOT = Path(__file__).resolve().parent


def run_soccer_audit(
    db_path: Path = ROOT / 'data/ledger/prospective.db',
    out_path: Path = ROOT / 'reports/daily/audits/soccer_audit.json',
) -> Dict[str, Any]:
    con = sqlite3.connect(f'file:{Path(db_path).resolve()}?mode=ro', uri=True)
    try:
        rows = con.execute(
            "SELECT f.event, f.start, f.p, f.baseline, s.outcome "
            "FROM forecasts f JOIN settlements s USING(sport, event) "
            "WHERE f.sport='soccer' ORDER BY f.start, f.event"
        ).fetchall()
    finally:
        con.close()

    outcomes = [int(r[4]) for r in rows]
    cand_p = [json.loads(r[2]) for r in rows]
    base_p = [json.loads(r[3]) for r in rows if r[3]]
    cand_picks = [int(np.argmax(x)) for x in cand_p]
    base_picks = [int(np.argmax(x)) for x in base_p]
    nd = [(a, b) for a, b in zip(base_picks, outcomes) if b != 1]

    report = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'policy': load_soccer_policy(),
        'settled_n': len(rows),
        'actual_outcomes': {'home': outcomes.count(0), 'draw': outcomes.count(1), 'away': outcomes.count(2)},
        'actual_draw_rate': round(outcomes.count(1) / len(rows), 4) if rows else 0.0,
        'predicted_draw_rate': {
            'candidate': round(float(np.mean([x[1] for x in cand_p])), 4) if cand_p else 0.0,
            'baseline': round(float(np.mean([x[1] for x in base_p])), 4) if base_p else 0.0,
        },
        'picks_count': {
            'baseline_home': base_picks.count(0),
            'baseline_draw': base_picks.count(1),
            'baseline_away': base_picks.count(2),
        },
        'win_rate_3way': {
            'candidate': round(sum(a == b for a, b in zip(cand_picks, outcomes)) / len(rows), 4) if rows else 0.0,
            'baseline': round(sum(a == b for a, b in zip(base_picks, outcomes)) / len(rows), 4) if rows else 0.0,
        },
        'win_rate_2way_excluding_draws': {
            'n': len(nd),
            'baseline': round(sum(a == b for a, b in nd) / len(nd), 4) if nd else 0.0,
        },
    }
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(json.dumps(report, indent=2), encoding='utf-8')
    return report


if __name__ == '__main__':
    print(json.dumps(run_soccer_audit(), indent=2))

"""Model Drift Detector for QISO settled predictions.

Tracks rolling accuracy per sport over a configurable sliding window (default 20 games).
Flags drift whenever:
  1. Current window accuracy drops below floor threshold (default < 55% winners or < 50% totals), OR
  2. Current window drops >= 10 percentage points below the sport's season baseline, OR
  3. Accuracy trends downward across consecutive windows (default 3 consecutive declining windows).

Persists drift alerts to logs/drift_alerts.json and generates plain-English spoken alerts.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

ROOT = Path(__file__).resolve().parent
DEFAULT_DRIFT_PATH = ROOT / 'logs/drift_alerts.json'


@dataclass(frozen=True)
class DriftConfig:
    window_size: int = 20
    step_size: int = 10
    winner_floor: float = 0.55
    totals_floor: float = 0.50
    baseline_drop_pts: float = 0.10
    consecutive_declines: int = 3


def analyze_sport_drift(
    sport: str,
    outcomes: List[int],
    market: str = 'winners',
    config: DriftConfig = DriftConfig(),
) -> Dict[str, Any]:
    """Evaluate rolling-window drift on chronological 0/1 outcomes for one sport."""
    sp = sport.upper()
    n = len(outcomes)
    if n < config.window_size:
        return {
            'sport': sp,
            'market': market,
            'n_settled': n,
            'drift_detected': False,
            'status': 'insufficient_data',
            'baseline_acc': round(float(np.mean(outcomes)), 4) if n else None,
            'current_window_acc': None,
            'windows': [],
            'reasons': [],
            'spoken_alert': f"No drift alert for {sp}: only {n} settled games so far.",
        }

    baseline = float(np.mean(outcomes))
    windows: List[float] = []
    step = max(1, int(config.step_size))
    w = int(config.window_size)
    # Build rolling windows ending at the latest game
    starts = list(range(0, n - w + 1, step))
    if starts[-1] != n - w:
        starts.append(n - w)
    for s in starts:
        windows.append(round(float(np.mean(outcomes[s:s + w])), 4))

    curr = windows[-1]
    floor = config.totals_floor if market == 'totals' else config.winner_floor
    reasons: List[str] = []

    if curr < floor:
        reasons.append('below_floor')
    if (baseline - curr) >= config.baseline_drop_pts:
        reasons.append('below_season_baseline')

    # Check consecutive declining windows (e.g. 3 declines means 4 points or 3 steps down;
    # support both: count trailing strict drops windows[i] < windows[i-1])
    declines = 0
    for i in range(len(windows) - 1, 0, -1):
        if windows[i] < windows[i - 1]:
            declines += 1
        else:
            break
    if declines >= config.consecutive_declines:
        reasons.append('consecutive_downward_trend')

    drift = len(reasons) > 0
    if drift:
        ref_acc = windows[-(declines + 1)] if declines > 0 and len(windows) > declines else baseline
        trend_phrase = (
            f"down {declines} windows in a row from {round(ref_acc * 100)} percent"
            if declines >= config.consecutive_declines
            else f"down from a {round(baseline * 100)} percent season baseline"
        )
        spoken = (
            f"Drift alert for {sp}: accuracy dropped to {round(curr * 100)} percent "
            f"over the last {w} games, {trend_phrase}."
        )
    else:
        spoken = f"{sp} is stable at {round(curr * 100)} percent over the last {w} games."

    return {
        'sport': sp,
        'market': market,
        'n_settled': n,
        'drift_detected': drift,
        'status': 'drift_alert' if drift else 'stable',
        'baseline_acc': round(baseline, 4),
        'current_window_acc': curr,
        'consecutive_declines': declines,
        'windows': windows[-6:],
        'reasons': reasons,
        'spoken_alert': spoken,
    }


def evaluate_all_sports(
    outcomes_by_sport: Dict[str, List[int]],
    config: DriftConfig = DriftConfig(),
    output_path: Optional[Path] = DEFAULT_DRIFT_PATH,
) -> Dict[str, Any]:
    results = {}
    alerts = []
    for sp, outs in sorted(outcomes_by_sport.items()):
        r = analyze_sport_drift(sp, outs, config=config)
        results[sp.upper()] = r
        if r['drift_detected']:
            alerts.append(r)

    payload = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'window_size': config.window_size,
        'alert_count': len(alerts),
        'alerts': alerts,
        'sports': results,
        'spoken_summary': (
            " ".join(a['spoken_alert'] for a in alerts)
            if alerts
            else "All tracked sports are stable with no model drift alerts."
        ),
    }
    if output_path is not None:
        p = Path(output_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(payload, indent=2), encoding='utf-8')
    return payload


def run_from_ledger(
    db_path: Path = ROOT / 'data/ledger/prospective.db',
    output_path: Optional[Path] = DEFAULT_DRIFT_PATH,
) -> Dict[str, Any]:
    if not Path(db_path).exists():
        return evaluate_all_sports({}, output_path=output_path)
    con = sqlite3.connect(f'file:{Path(db_path).resolve()}?mode=ro', uri=True)
    try:
        rows = con.execute(
            "SELECT f.sport, f.baseline, s.outcome FROM forecasts f JOIN settlements s USING(sport, event) "
            "WHERE f.baseline IS NOT NULL ORDER BY f.start, f.event"
        ).fetchall()
    finally:
        con.close()
    by_sp: Dict[str, List[int]] = {}
    for sp, b_s, out in rows:
        b = json.loads(b_s)
        pick = int(np.argmax(b))
        by_sp.setdefault(sp, []).append(1 if pick == int(out) else 0)
    return evaluate_all_sports(by_sp, output_path=output_path)

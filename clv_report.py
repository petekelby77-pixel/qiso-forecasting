"""Generate CLV Summary Report (reports/daily/audits/clv_summary.json)."""
from __future__ import annotations

import json
from pathlib import Path

from qiso.clv_tracker import CLVTracker, DEFAULT_CLV_DB

ROOT = Path(__file__).resolve().parent


def generate_clv_report(
    db_path: Path = DEFAULT_CLV_DB,
    out_path: Path = ROOT / 'reports/daily/audits/clv_summary.json',
):
    tr = CLVTracker(db_path)
    try:
        summary = tr.summary()
    finally:
        tr.close()
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(json.dumps(summary, indent=2), encoding='utf-8')
    return summary


if __name__ == '__main__':
    print(json.dumps(generate_clv_report(), indent=2))

#!/usr/bin/env python3
"""Display-only crypto forecast tracker CLI.

  python scripts/crypto_forecast.py forecast [--assets BTC ETH XRP SOL] [--allow-duplicate]
  python scripts/crypto_forecast.py grade
  python scripts/crypto_forecast.py show

No trading, no money. Logs to data/crypto/.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from qiso import crypto_tracker as ct  # noqa: E402


def print_forecasts(rows):
    hdr = f"{'asset':5} {'hz':4} {'target UTC':10} {'dir':4} {'P(up)':>6} {'spot':>12} {'predicted':>12} {'1sd low':>12} {'1sd high':>12}  source"
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        print(f"{r['asset']:5} {r['horizon']:4} {r['target_date_utc']:10} {r['direction']:4} "
              f"{float(r['prob_up']):6.3f} {ct.fmt_price(r['spot']):>12} {ct.fmt_price(r['predicted_close']):>12} "
              f"{ct.fmt_price(r['range_low_1sd']):>12} {ct.fmt_price(r['range_high_1sd']):>12}  {r['history_source']}")


def print_record(summary):
    hdr = f"{'asset':5} {'hz':4} {'logged':>6} {'graded':>6} {'pend':>5} {'W':>3} {'L':>3} {'P':>3} {'hit':>6} {'brier':>6} {'base':>6} {'skill':>7}"
    print(hdr)
    print("-" * len(hdr))
    for s in summary:
        print(f"{s['asset']:5} {s['horizon']:4} {s['forecasts_logged']:6} {s['graded']:6} {s['pending']:5} "
              f"{s['wins']:3} {s['losses']:3} {s['pushes']:3} {s['hit_rate'] or '-':>6} {s['mean_brier'] or '-':>6} "
              f"{s['mean_baseline_brier'] or '-':>6} {s['brier_skill_vs_baseline'] or '-':>7}")


def main():
    ap = argparse.ArgumentParser(description="QISO display-only crypto forecast tracker")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("forecast", help="generate and log forecasts")
    f.add_argument("--assets", nargs="+", default=ct.DEFAULT_ASSETS,
                   choices=ct.DEFAULT_ASSETS + ct.OPTIONAL_ASSETS)
    f.add_argument("--allow-duplicate", action="store_true",
                   help="log even if this asset/horizon/target date is already logged")
    sub.add_parser("grade", help="grade forecasts whose target close has passed")
    sub.add_parser("show", help="print logged forecasts and the record")
    a = ap.parse_args()

    if a.cmd == "forecast":
        res = ct.run_forecast(a.assets, allow_duplicate=a.allow_duplicate)
        print(f"Run {res['run_id']} (display-only, no money)")
        if res["rows"]:
            print_forecasts(res["rows"])
            npath = ct.write_notion_csv(res["rows"], res["run_id"])
            print(f"Logged {len(res['rows'])} rows to {os.path.relpath(res['path'], ct.ROOT)}")
            print(f"Notion-shaped rows: {os.path.relpath(npath, ct.ROOT)}")
        for p in res["problems"]:
            print("NOTE:", p)
        return 0 if res["rows"] or not res["problems"] else 1
    if a.cmd == "grade":
        res = ct.grade()
        print(f"Newly graded: {res['newly_graded']}")
        print_record(res["summary"])
        print(f"Record written to {os.path.relpath(res['record_path'], ct.ROOT)}")
        for p in res["problems"]:
            print("NOTE:", p)
        return 0
    if a.cmd == "show":
        rows = ct.read_forecasts()
        print_forecasts(rows)
        if os.path.exists(ct.RECORD_CSV):
            import csv
            with open(ct.RECORD_CSV, newline="") as fh:
                print()
                print_record(list(csv.DictReader(fh)))
        return 0


if __name__ == "__main__":
    sys.exit(main())

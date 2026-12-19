"""Evaluate paired settled forecasts directly from the frozen paper ledger."""
import argparse
import json
from pathlib import Path
from challenger.ledger_cli import verify
from challenger.prospective_ledger import Ledger
from challenger.paired_uncertainty import compare


def audit(ledger):
    result = {}
    for sport in sorted(ledger.manifest['sports']):
        rows = ledger.db.execute('''SELECT f.event,f.start,f.p,f.baseline,s.outcome
            FROM forecasts f JOIN settlements s USING(sport,event)
            WHERE f.version=? AND f.sport=? ORDER BY f.start,f.event''',
            (ledger.version,sport)).fetchall()
        pairs = [(e,t,json.loads(p),json.loads(b),y) for e,t,p,b,y in rows if json.loads(b) is not None]
        result[sport] = {**compare(pairs), 'settled_without_baseline':len(rows)-len(pairs)}
    return {'promotion':'not_authorized','timestamp_provenance':'locally asserted', 'sports':result}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db',type=Path,required=True)
    args=parser.parse_args()
    if not args.db.is_file(): parser.error('existing ledger required')
    root=Path(__file__).resolve().parents[1]
    manifest=root/'challenger/results/prospective_freeze.json'
    verify(root,manifest)
    ledger=Ledger(args.db,manifest)
    try: print(json.dumps(audit(ledger),indent=2))
    finally: ledger.db.close()

if __name__=='__main__': main()

"""Replay captured scoreboards into a frozen ledger, in observation order."""
import argparse, json
from pathlib import Path
from challenger.snapshot import load
from challenger.ledger_cli import verify
from challenger.prospective_ledger import Ledger, stamp
from challenger.settlement_bridge import reconcile, SPORTS

def replay(ledger, paths):
    snapshots=[]
    for path in paths:
        frame, observed=load(path)
        sport=json.loads(Path(path).read_text())['sport']
        if sport not in SPORTS: raise ValueError('unknown sport')
        snapshots.append((stamp(observed),str(path),sport,frame))
    results=[]
    for observed,path,sport,frame in sorted(snapshots,key=lambda x:x[:2]):
        results.append(dict(path=path,observed_at=observed,**reconcile(ledger,frame,sport,observed)))
    return results

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--db',required=True); p.add_argument('directory',type=Path); a=p.parse_args()
    root=Path(__file__).resolve().parents[1]; manifest=root/'challenger/results/prospective_freeze.json'; verify(root,manifest)
    ledger=Ledger(a.db,manifest)
    try: print(json.dumps({'snapshots':replay(ledger,a.directory.glob('*.json')),'report':ledger.report()},indent=2))
    finally: ledger.db.close()
if __name__=='__main__': main()

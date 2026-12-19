"""Offline schedule/result interchange for the frozen prospective ledger."""
import argparse, json
from pathlib import Path
from challenger.freeze import digest
from challenger.prospective_ledger import Ledger

def verify(root, manifest):
    m=json.loads(manifest.read_text())
    for name, expected in m['code_sha256'].items():
        if digest(root/'challenger'/name)!=expected: raise ValueError('code mismatch: '+name)
    for sport, spec in m['sports'].items():
        if digest(root/'challenger/results'/spec['source'])!=spec['sha256']: raise ValueError('archive mismatch: '+sport)
    return m

def ingest(ledger, records):
    # Serialize writers; never replace a live database with a stale copy.
    with ledger.transaction():
        for r in records:
            r=dict(r); kind=r.pop('kind')
            if kind=='forecast': ledger.record(**r)
            elif kind=='settlement': ledger.settle(**r)
            else: raise ValueError('unknown record kind')

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--db',required=True); p.add_argument('--batch',type=Path); p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]); a=p.parse_args()
    manifest=a.root/'challenger/results/prospective_freeze.json'; verify(a.root,manifest)
    ledger=Ledger(a.db,manifest)
    if a.batch: ingest(ledger,[json.loads(line) for line in a.batch.read_text().splitlines() if line.strip()])
    print(json.dumps(ledger.report(),indent=2)); ledger.db.close()
if __name__=='__main__': main()

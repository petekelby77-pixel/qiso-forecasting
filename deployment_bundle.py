"""Build a minimal read-only deployment archive, excluding private/raw data."""
import json, zipfile
from pathlib import Path
from challenger.ledger_cli import verify

def build(root, destination):
    root=Path(root); manifest=root/'challenger/results/prospective_freeze.json'
    m=verify(root,manifest)
    names={'web_service.py','render.yaml','challenger/ledger_cli.py','challenger/prospective_ledger.py','challenger/ledger_db.py','challenger/freeze.py','challenger/results/prospective_freeze.json'}
    names.update('challenger/'+n for n in m['code_sha256'])
    names.update('challenger/results/'+v['source'] for v in m['sports'].values())
    # Frozen CSVs are required by integrity checks; retain them, not unrelated caches.
    with zipfile.ZipFile(destination,'w',zipfile.ZIP_DEFLATED) as z:
        for n in sorted(names): z.write(root/n,n)
        z.writestr('requirements.txt',(root/'requirements.txt').read_text())
    return sorted(names)
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(); p.add_argument('destination'); a=p.parse_args(); print(json.dumps(build(Path(__file__).resolve().parent,a.destination)))

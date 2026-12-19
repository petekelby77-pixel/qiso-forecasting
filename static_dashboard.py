"""Export a public-safe static dashboard after local archive verification."""
import json
from pathlib import Path
from web_service import status, page

def export(destination):
    s=status()
    dest=Path(destination); dest.mkdir(parents=True,exist_ok=True)
    (dest/'index.html').write_text(page(s),encoding='utf-8')
    (dest/'status.json').write_text(json.dumps(s,indent=2),encoding='utf-8')
    return dest

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(); p.add_argument('destination'); export(p.parse_args().destination)

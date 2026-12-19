"""Ingest downloaded public CSV or fetch from an internet-enabled computer."""
import argparse,hashlib,json,io
from pathlib import Path
from datetime import datetime,timezone
from urllib.request import Request,urlopen
import pandas as pd
from qiso.sources import normalize_nfl,normalize_football_data,clean
URLS={
'nflverse':'https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv',
'soccer_epl_2324':'https://www.football-data.co.uk/mmz4281/2324/E0.csv',
'soccer_epl_2425':'https://www.football-data.co.uk/mmz4281/2425/E0.csv',
'soccer_epl_2526':'https://www.football-data.co.uk/mmz4281/2526/E0.csv',
}
def ingest(source,output,input_csv=None,timeout=30):
    if source not in ['nflverse','soccer_epl_2324','soccer_epl_2425','soccer_epl_2526','normalized']:
        raise ValueError('Unsupported source')
    if input_csv:
        raw=Path(input_csv).read_bytes();origin=str(Path(input_csv).resolve())
    else:
        if source=='normalized':raise ValueError('normalized requires --input-csv')
        origin=URLS[source]
        with urlopen(Request(origin,headers={'User-Agent':'QISO-v8-research/1.0'}),timeout=timeout) as r:raw=r.read()
    if not raw:raise ValueError('Empty dataset')
    df=pd.read_csv(io.BytesIO(raw),low_memory=False)
    out=normalize_nfl(df) if source=='nflverse' else normalize_football_data(df) if source.startswith('soccer_') else clean(df)
    dest=Path(output);dest.parent.mkdir(parents=True,exist_ok=True);out.to_csv(dest,index=False)
    provenance={'source':source,'origin':origin,'sha256':hashlib.sha256(raw).hexdigest(),'retrieved_utc':datetime.now(timezone.utc).isoformat(),'rows':len(out),'first_date':str(out.date.min().date()),'last_date':str(out.date.max().date()),'draws_excluded':True,'notes':'Verify source license, completeness, and season boundaries before external distribution.'}
    dest.with_suffix('.provenance.json').write_text(json.dumps(provenance,indent=2))
    return provenance
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',required=True,choices=['nflverse','soccer_epl_2324','soccer_epl_2425','soccer_epl_2526','normalized']);p.add_argument('--input-csv');p.add_argument('--output',required=True);p.add_argument('--timeout',type=int,default=30)
    a=p.parse_args();print(json.dumps(ingest(a.source,a.output,a.input_csv,a.timeout),indent=2))

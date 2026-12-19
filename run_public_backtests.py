"""Reproducible public historical dataset collection and season backtests."""
import argparse,json,traceback
from pathlib import Path
from ingest_v8 import ingest
from backtest_v8 import backtest

SOURCES=['nflverse','soccer_epl_2324','soccer_epl_2425','soccer_epl_2526']

def execute(output='reports/public', sources=None, require_success=False):
    root=Path(output);root.mkdir(parents=True,exist_ok=True)
    sources=SOURCES if sources is None else sources
    status=[]; soccer=[]
    for source in sources:
        target=root/'raw'/f'{source}.csv'
        try:
            meta=ingest(source,str(target),timeout=45)
            status.append({'source':source,'status':'downloaded','rows':meta['rows'],'sha256':meta['sha256']})
            if source.startswith('soccer_'):soccer.append(target)
            else:
                result=backtest(str(target),str(root/'backtests'/source))
                status.append({'source':source,'status':'backtested','rows':result['rows'],'multi_season_evaluation':result['multi_season_evaluation']})
        except Exception as e:
            status.append({'source':source,'status':'error','error':f'{type(e).__name__}: {e}'})
    if soccer:
        try:
            import pandas as pd
            combined=pd.concat([pd.read_csv(f) for f in soccer],ignore_index=True)
            combined=combined.drop_duplicates(subset=['date','sport','home_team','away_team'])
            combined=combined.sort_values('date')
            path=root/'raw'/'soccer_epl_combined.csv';combined.to_csv(path,index=False)
            result=backtest(str(path),str(root/'backtests'/'soccer_epl'))
            status.append({'source':'soccer_epl_combined','status':'backtested','rows':result['rows'],'multi_season_evaluation':result['multi_season_evaluation']})
        except Exception as e:
            status.append({'source':'soccer_epl_combined','status':'error','error':f'{type(e).__name__}: {e}'})
    (root/'download_status.json').write_text(json.dumps(status,indent=2))
    ok=any(s['status']=='backtested' and s.get('multi_season_evaluation') for s in status)
    if require_success and not ok:raise RuntimeError('No successful multi-season backtest; inspect download_status.json')
    return status

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',default='reports/public');p.add_argument('--require-success',action='store_true');p.add_argument('--sources',nargs='+',choices=SOURCES)
    args=p.parse_args();print(json.dumps(execute(args.output,args.sources,args.require_success),indent=2))

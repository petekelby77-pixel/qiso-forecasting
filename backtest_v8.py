"""Run chronological predictions, season-by-season evaluation, and offline dashboard."""
import argparse,json
from pathlib import Path
from qiso.data import load_games
from qiso.seasonal import season_report,add_season
from predict import run
from app import generate

def backtest(input_csv,output,min_train=60):
    dest=Path(output);dest.mkdir(parents=True,exist_ok=True)
    data=load_games(input_csv)
    if len(data)<10:raise ValueError('Need at least 10 completed games')
    preds=run(data,min_train=min_train)
    preds=add_season(preds)
    preds.to_csv(dest/'predictions_by_season.csv',index=False)
    report=season_report(preds)
    report.to_csv(dest/'season_metrics.csv',index=False)
    meta={'rows':len(data),'sports':sorted(data.sport.unique().tolist()),'seasons':{str(k):sorted([int(x) for x in g.season.unique()]) for k,g in add_season(data).groupby('sport')},'multi_season_evaluation':not report.empty,'caveat':'Season metrics are prequential, with models trained on earlier games; first season is excluded. No live odds or verified profitability.'}
    (dest/'run_manifest.json').write_text(json.dumps(meta,indent=2))
    generate(input_csv, dest/'dashboard', min_train=min_train, predictions=preds)
    return meta
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--output',default='reports/v8');p.add_argument('--min-train',type=int,default=60)
    a=p.parse_args();print(json.dumps(backtest(a.input,a.output,a.min_train),indent=2))

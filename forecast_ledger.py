"""Evaluate first verified pregame forecast per event; cached forecasts excluded."""
import argparse,json
from pathlib import Path
import pandas as pd
from daily_qiso import dataset

def audit(reports, history):
    first={}; scores={}; rejected=0
    for path in sorted(reports.glob('*.json')):
        report=json.loads(path.read_text())
        for row in report.get('forecasts',[]):
            try:
                if row.get('pregame_verified') is not True: raise ValueError()
                t=pd.Timestamp(report['generated_at_utc']); start=pd.Timestamp(row['start_utc'])
                if t.tzinfo is None or start.tzinfo is None or not t<start: raise ValueError()
                p=[float(row[k]) for k in ('p_home','p_draw','p_away')]
                if not all(0<=x<=1 for x in p) or abs(sum(p)-1)>1e-6: raise ValueError()
                key=(row['sport'],str(row['event_id']),row['home_team'],row['away_team'])
                if key not in first or t<first[key][0]: first[key]=(t,p)
            except (ValueError,TypeError,KeyError): rejected+=1
    for sport in {k[0] for k in first}:
        path=history/f'{sport}.csv'
        if not path.exists(): continue
        for row in dataset(path,sport).dropna(subset=['home_score','away_score']).to_dict('records'):
            if pd.isna(row.get('event_id')): continue
            key=(sport,str(row['event_id']),row['home_team'],row['away_team'])
            scores[key]=0 if row['home_score']>row['away_score'] else 2 if row['home_score']<row['away_score'] else 1
    import math
    results={}
    for key,(_,p) in first.items():
        if key not in scores: continue
        y=scores[key]; pick=max(range(3),key=p.__getitem__)
        results.setdefault(key[0],[]).append((int(pick==y),-math.log(max(p[y],1e-15)),sum((v-int(i==y))**2 for i,v in enumerate(p)),p[pick]))
    return {'eligible':len(first),'rejected':rejected,'settled':sum(map(len,results.values())), 'sports':{s:{'n':len(r),'accuracy':sum(x[0] for x in r)/len(r),'log_loss':sum(x[1] for x in r)/len(r),'multiclass_brier':sum(x[2] for x in r)/len(r),'mean_top_confidence':sum(x[3] for x in r)/len(r)} for s,r in results.items()}}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--reports',type=Path,required=True); p.add_argument('--history',type=Path,required=True); a=p.parse_args(); print(json.dumps(audit(a.reports,a.history),indent=2))

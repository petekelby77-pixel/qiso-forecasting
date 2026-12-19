"""Date-batched team residual correction; fixed settings, exploratory only."""
import json
from pathlib import Path
from collections import defaultdict
import numpy as np
import pandas as pd
from challenger.run import metrics

def correct(d, alpha=.1, shrink=.5):
    d=d.copy(); d.date=pd.to_datetime(d.date); d=d.sort_values('date',kind='stable'); state=defaultdict(float); out=[]
    for _,g in d.groupby('date'):
        g=g.copy(); p=g.p.to_numpy(float)
        if not np.isfinite(p).all() or ((p<0)|(p>1)).any(): raise ValueError('invalid probability')
        h=g.home_team.astype(str); a=g.away_team.astype(str)
        signal=np.array([state[x]-state[z] for x,z in zip(h,a)])
        g['p_residual']=np.clip(p+shrink*signal, .001,.999); out.append(g)
        residual=(g.home_score>g.away_score).to_numpy(float)-p
        updates=defaultdict(list)
        for x,z,r in zip(h,a,residual): updates[x].append(r); updates[z].append(-r)
        for t,rs in updates.items(): state[t]=(1-alpha)*state[t]+alpha*np.mean(rs)
    return pd.concat(out,ignore_index=True)

def run():
    root=Path(__file__).parent/'results'; report={}
    for sport in ['NFL','CFB','NBA','NCAAB','NHL','soccer']:
        d=correct(pd.read_csv(root/f'{sport}_bayesian.csv')); y=(d.home_score>d.away_score).astype(int)
        report[sport]={'n':len(d),'original':metrics(y,d.p),'corrected':metrics(y,d.p_residual)}
        d.to_csv(root/f'{sport}_residual.csv',index=False)
    (root/'team_residual_metrics.json').write_text(json.dumps(report,indent=2)); print(json.dumps(report,indent=2))
if __name__=='__main__': run()

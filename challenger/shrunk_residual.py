"""Fixed nonlinear, sample-size-shrunk logit correction; retrospective research."""
from collections import defaultdict
from pathlib import Path
import json
import numpy as np
import pandas as pd
from scipy.special import expit, logit
from challenger.run import metrics

def correct(d):
    d=d.copy(); d.date=pd.to_datetime(d.date).dt.normalize(); d=d.sort_values('date',kind='stable')
    state=defaultdict(float); count=defaultdict(float); out=[]
    for _,g in d.groupby('date'):
        g=g.copy(); p=g.p.to_numpy(float)
        if not np.isfinite(p).all() or ((p<0)|(p>1)).any(): raise ValueError('invalid probability')
        h=g.home_team.astype(str); a=g.away_team.astype(str)
        def rating(t): return state[t]/(count[t]+10)
        signal=np.array([rating(x)-rating(z) for x,z in zip(h,a)])
        g['p_shrunk']=expit(logit(np.clip(p,.001,.999))+.5*np.tanh(4*signal)); out.append(g)
        updates=defaultdict(list)
        for x,z,r in zip(h,a,(g.home_score>g.away_score).to_numpy(float)-p): updates[x].append(r); updates[z].append(-r)
        for t,rs in updates.items(): state[t]=.95*state[t]+sum(rs); count[t]=.95*count[t]+len(rs)
    return pd.concat(out,ignore_index=True)

def run():
    root=Path(__file__).parent/'results'; report={}
    for sport in ['NFL','CFB','NBA','NCAAB','NHL','soccer']:
        d=correct(pd.read_csv(root/f'{sport}_residual.csv')); y=(d.home_score>d.away_score).astype(int)
        report[sport]={'n':len(d),**{k:metrics(y,d[k]) for k in ['p','p_residual','p_shrunk']}}
        d.to_csv(root/f'{sport}_shrunk.csv',index=False)
    (root/'shrunk_metrics.json').write_text(json.dumps(report,indent=2)); print(json.dumps(report,indent=2))
if __name__=='__main__': run()

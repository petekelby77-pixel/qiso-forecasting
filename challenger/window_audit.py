"""Retrospective paired calendar-year audit; no model selection or fresh holdout claim."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
from challenger.run import metrics

def paired(y,a,b,dates,seed=42):
    delta=(y-a)**2-(y-b)**2
    # Resample calendar weeks as clusters, preserving within-week dependence.
    groups=pd.DataFrame({'d':delta,'week':pd.to_datetime(dates).dt.to_period('W').astype(str)}).groupby('week').d.agg(['sum','count']).to_numpy()
    rng=np.random.default_rng(seed); idx=rng.integers(len(groups),size=(4000,len(groups))); samples=groups[idx].sum(axis=1); ci=np.quantile(samples[:,0]/samples[:,1],[.025,.975])
    return {'delta_brier':float(np.mean(delta)),'cluster_ci95':ci.tolist(),'weeks':len(groups)}

def audit(d,base):
    d=d.copy(); d.date=pd.to_datetime(d.date); assert not d.duplicated(['date','home_team','away_team']).any()
    cols=[base,'p_bayes','equal_mix']; d['equal_mix']=(d[base]+d.p_bayes)/2
    assert np.isfinite(d[cols]).all().all() and ((d[cols]>=0)&(d[cols]<=1)).all().all()
    result={}
    for label,g in [('all',d),*[(str(k),v) for k,v in d.groupby(d.date.dt.year)]]:
        y=(g.home_score>g.away_score).astype(int).to_numpy(); b=g[base].to_numpy()
        result[label]={'n':len(g),'metrics':{c:metrics(y,g[c].to_numpy()) for c in cols},'paired':{c:paired(y,g[c].to_numpy(),b,g.date) for c in cols[1:]}}
    return result

def run():
    root=Path(__file__).parent/'results'; report={s:audit(pd.read_csv(root/f'{s}_bayesian.csv'),b) for s,b in [('NFL','p_blend'),('CFB','p')]}; (root/'window_audit.json').write_text(json.dumps(report,indent=2)); return report
if __name__=='__main__': print(json.dumps(run(),indent=2))

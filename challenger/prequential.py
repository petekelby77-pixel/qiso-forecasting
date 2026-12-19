"""Date-batched online mixture; archived evaluation is exploratory, not fresh."""
import numpy as np
import pandas as pd
import json
from pathlib import Path
from challenger.run import metrics

def online(d, columns, eta=1.):
    d=d.copy(); d.date=pd.to_datetime(d.date); d=d.sort_values('date',kind='stable'); weights=np.ones(len(columns))/len(columns); out=[]
    for _,g in d.groupby('date'):
        p=g[columns].to_numpy(float)
        if not np.isfinite(p).all() or ((p<0)|(p>1)).any(): raise ValueError('invalid probabilities')
        y=(g.home_score>g.away_score).to_numpy(float)
        g=g.copy(); g['p_online']=p@weights
        for i,c in enumerate(columns): g['weight_'+c]=weights[i]
        out.append(g)
        loss=((p-y[:,None])**2).sum(axis=0); logw=np.log(np.maximum(weights,1e-300))-eta*loss; weights=np.exp(logw-logw.max()); weights/=weights.sum()
    return pd.concat(out,ignore_index=True)

def run():
    root=Path(__file__).parent/'results'; report={}
    for sport,cols in [('NFL',['p','p_bayes','p_blend']),('CFB',['p','p_bayes']),('NBA',['p','p_bayes']),('NCAAB',['p','p_bayes']),('NHL',['p','p_bayes']),('soccer',['p','p_bayes'])]:
        d=online(pd.read_csv(root/f'{sport}_bayesian.csv'),cols); d['p_equal']=d[cols].mean(axis=1); y=(d.home_score>d.away_score).astype(int); report[sport]={'n':len(d),'metrics':{c:metrics(y,d[c]) for c in cols+['p_online','p_equal']},'final_preupdate_weights':{c:float(d['weight_'+c].iloc[-1]) for c in cols}}; d.to_csv(root/f'{sport}_online.csv',index=False)
    (root/'online_metrics.json').write_text(json.dumps(report,indent=2)); print(json.dumps(report,indent=2))
if __name__=='__main__': run()

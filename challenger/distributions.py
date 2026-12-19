"""Fixed, retrospective low-score distribution challenger; no market inputs."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
from scipy.stats import skellam
from challenger.run import metrics

def probabilities(home, away, overtime=False):
    h,a=np.maximum(home,.05),np.maximum(away,.05)
    win=skellam.sf(0,h,a); draw=skellam.pmf(0,h,a); loss=skellam.cdf(-1,h,a)
    if overtime:
        # Symmetric extra-time allocation; not a fitted overtime model.
        win=win+draw/2; loss=loss+draw/2; draw=np.zeros_like(draw)
    return np.stack([win,draw,loss],axis=-1)

def score(y,p):
    return dict(brier=float(np.mean(np.sum((np.eye(3)[y]-p)**2,axis=1))),logloss=float(-np.log(np.clip(p[np.arange(len(y)),y],1e-12,1)).mean()))

def run():
    root=Path(__file__).resolve().parent/'results'; report={}
    for sport in ['NHL','soccer']:
        d=pd.read_csv(root/'multisport'/f'{sport}.csv'); y=np.where(d.home_score>d.away_score,0,np.where(d.home_score==d.away_score,1,2)); ot=sport=='NHL'
        old=d[['p','p_draw','p_away']].to_numpy(); new=probabilities(d.ph,d.pa,ot)
        report[sport]={'n':len(d),'actual_draws':int(sum(y==1)),'old_binary':metrics(y==0,old[:,0]),'new_binary':metrics(y==0,new[:,0]),'old_multiclass':score(y,old),'new_multiclass':score(y,new)}
        if ot:
            adjusted=old.copy(); adjusted[:,0]+=old[:,1]/2; adjusted[:,2]+=old[:,1]/2; adjusted[:,1]=0
            report[sport]['normal_overtime_adjusted']=metrics(y==0,adjusted[:,0])
        d[['next_home','next_draw','next_away']]=new; d.to_csv(root/f'{sport}_distribution.csv',index=False)
    (root/'distribution_metrics.json').write_text(json.dumps(report,indent=2)); print(json.dumps(report,indent=2))
if __name__=='__main__': run()

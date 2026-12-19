"""Experimental sequential Gaussian team margin filter; fixed hyperparameters, no market inputs."""
from collections import defaultdict
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.special import ndtr
from challenger.run import metrics
from challenger.multisport import load

def forecast(d):
    d=d.copy(); d.date=pd.to_datetime(d.date).dt.normalize()
    ratings=defaultdict(float); variance=defaultdict(lambda: .5); last={}; scale2=0.; adv=0.; n=0; rows=[]
    for date, games in d.sort_values('date').groupby('date'):
        updates=[]
        for g in games.itertuples():
            h,a=g.home_team,g.away_team
            for t in (h,a):
                if t in last: variance[t]=min(.5,variance[t]+.002*max(0,(date-last[t]).days))
                last[t]=date
            scale=max(scale2**.5,1.); neutral=str(g.neutral_site).lower() in ('true','1','1.0'); mu=ratings[h]-ratings[a]+(0 if neutral else adv/scale)
            vh,va=variance[h],variance[a]; total=1+vh+va
            p=float(ndtr((mu-.5/scale)/total**.5))
            if n>=200: rows.append(dict(date=date,home_team=h,away_team=a,p_bayes=p))
            updates.append((h,a,(g.home_score-g.away_score)/scale-mu,vh,va,total,g.home_score-g.away_score,neutral))
        for h,a,e,vh,va,total,m,neutral in updates:
            ratings[h]+=vh/total*e; ratings[a]-=va/total*e
            variance[h]=max(.005,variance[h]-vh*vh/total); variance[a]=max(.005,variance[a]-va*va/total)
            rate=1/(n+1) if n<100 else .01
            scale2+=rate*(m*m-scale2)
            if not neutral: adv+=rate*(m-adv)
            n+=1
    return pd.DataFrame(rows)

def run():
    import json
    root=Path(__file__).resolve().parents[1]; report={}
    for sport in ['NFL','NBA','NCAAB','CFB','NHL','soccer']:
        if sport=='NFL':
            d=pd.read_csv(root/'data/nflverse_games_core.csv').rename(columns={'gameday':'date'}); d['neutral_site']=d.location.eq('Neutral'); old=pd.read_csv(root/'challenger/results/nfl_matched.csv',parse_dates=['date'])
        else:
            d=load(sport); old=pd.read_csv(root/'challenger/results/multisport'/f'{sport}.csv',parse_dates=['date'])
        pred=forecast(d.dropna(subset=['home_score','away_score'])); j=old.merge(pred,on=['date','home_team','away_team'],validate='one_to_one'); y=(j.home_score>j.away_score).astype(int)
        report[sport]={'n':len(j),'previous':metrics(y,j.p),'bayesian':metrics(y,j.p_bayes)}
        if 'p_blend' in j: report[sport]['original']=metrics(y,j.p_blend)
        j.to_csv(root/'challenger/results'/f'{sport}_bayesian.csv',index=False)
    (root/'challenger/results/bayesian_metrics.json').write_text(json.dumps(report,indent=2)); print(json.dumps(report,indent=2))
if __name__=='__main__': run()

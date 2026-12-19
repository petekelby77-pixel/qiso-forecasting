"""Independent score model: date-batched exponentially weighted team attack/defence."""
import pandas as pd
import numpy as np
from scipy.special import ndtr
from collections import defaultdict
from pathlib import Path

def forecast(df, alpha=.08):
    df=df.copy(); df['date']=pd.to_datetime(df.date).dt.normalize(); df=df.dropna(subset=['home_score','away_score']).sort_values('date'); assert not df.duplicated(['date','home_team','away_team']).any()
    teams=defaultdict(lambda: np.zeros(2)); mean=0.; adv=0.; var=0.; n=0; rows=[]
    for date, games in df.groupby('date'):
        updates=[]
        for g in games.itertuples():
            h,a=teams[g.home_team],teams[g.away_team]; neutral= str(g.neutral_site).lower() in ('true','1','1.0'); advantage=0 if neutral else adv
            ph=mean+advantage/2+h[0]+a[1]; pa=mean-advantage/2+a[0]+h[1]; margin=ph-pa
            if n>=200:
                sd=max(var**.5,.5); p=float(ndtr((margin-.5)/sd)); draw=float(ndtr((.5-margin)/sd)-ndtr((-.5-margin)/sd)); rows.append(dict(date=date,home_team=g.home_team,away_team=g.away_team,home_score=g.home_score,away_score=g.away_score,ph=ph,pa=pa,p=p,p_draw=draw,p_away=1-p-draw,baseline=float(ndtr(((0 if neutral else adv)-.5)/sd))))
            updates.append((g,ph,pa,neutral))
        for g,ph,pa,neutral in updates:
            eh=g.home_score-ph; ea=g.away_score-pa; rate=1/(n+1) if n<100 else .01
            mean+=rate*((g.home_score+g.away_score)/2-mean)
            if not neutral: adv+=rate*(g.home_score-g.away_score-adv)
            var+=(rate*((eh-ea)**2-var)); n+=1
            teams[g.home_team]+=alpha*np.array([eh,ea])/2; teams[g.away_team]+=alpha*np.array([ea,eh])/2
    return pd.DataFrame(rows)

def metrics(y,p):
    p=np.clip(p,1e-6,1-1e-6); return dict(brier=float(np.mean((y-p)**2)),logloss=float(-np.mean(y*np.log(p)+(1-y)*np.log(1-p))),bias=float(np.mean(p-y)))

if __name__=='__main__':
    root=Path(__file__).resolve().parents[1]; out=root/'challenger/results'; out.mkdir(exist_ok=True)
    df=pd.read_csv(root/'data/nflverse_games_core.csv').rename(columns={'gameday':'date'}); df['neutral_site']=df.location.eq('Neutral'); pred=forecast(df); pred=pred[pred.date>='2020-01-11']; base=pd.read_csv(root/'challenger/baseline.csv',parse_dates=['date']); joined=pred.merge(base[['date','home_team','away_team','home_score','away_score','p_blend']],on=['date','home_team','away_team','home_score','away_score'],validate='one_to_one'); y=(joined.home_score>joined.away_score).astype(int); print(len(joined)); report={k:metrics(y,joined[k]) for k in ['p','p_blend','baseline']}; print(report); joined.to_csv(out/'nfl_matched.csv',index=False); import json; (out/'metrics.json').write_text(json.dumps(report,indent=2))

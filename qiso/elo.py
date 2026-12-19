import math
import pandas as pd
PARAMS={'cbb':(18,70),'cfb':(22,65),'nba':(20,55),'nfl':(20,48),'nhl':(18,35),'soccer':(24,60)}
class Elo:
    def __init__(self,sport):
        self.sport=str(sport).lower();self.k,self.home_adv=PARAMS.get(self.sport,(20,50));self.r={}
    def rating(self,t):return self.r.get(t,1500.)
    def prob(self,h,a,neutral=False):
        adv=0 if neutral else self.home_adv
        return 1/(1+10**((self.rating(a)-self.rating(h)-adv)/400))
    def update(self,row):
        h,a=row['home_team'],row['away_team'];p=self.prob(h,a,bool(row.get('neutral_site',False)))
        margin=float(row['home_score']-row['away_score']); outcome=1 if margin>0 else (0.5 if margin==0 else 0)
        mult=min(1.8,1+0.08*math.log1p(abs(margin)))
        change=self.k*mult*(outcome-p);self.r[h]=self.rating(h)+change;self.r[a]=self.rating(a)-change
        return p
def walk_forward(df):
    records=[]
    for sport,grp in df.groupby('sport',sort=False):
        model=Elo(sport)
        for _,row in grp.sort_values('date').iterrows():
            p=model.prob(row.home_team,row.away_team,bool(row.get('neutral_site',False)))
            records.append({'date':row.date,'sport':sport,'home_team':row.home_team,'away_team':row.away_team,'home_score':row.home_score,'away_score':row.away_score,'home_win':int(row.home_score>row.away_score),'p_home':p})
            model.update(row.to_dict())
    return pd.DataFrame(records).sort_values(['sport','date']).reset_index(drop=True)

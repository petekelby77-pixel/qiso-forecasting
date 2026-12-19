"""Chronological, season-based evaluation. Each prediction is made before its game."""
import pandas as pd
from .metrics import score

def add_season(df):
    out=df.copy()
    out['date']=pd.to_datetime(out['date'])
    if 'season' not in out.columns or out['season'].isna().any():
        # NFL/NBA/NHL/CBB/CFB use the season's start year; soccer uses Aug-Jul.
        year=out.date.dt.year
        month=out.date.dt.month
        sport=out.sport.astype(str).str.lower()
        start=year.where(~((sport.isin(['nba','nhl','cbb','soccer'])) & (month<7)),year-1)
        # NFL/CFB calendar seasons use calendar year even for Jan/Feb playoffs: approximate Jan/Feb to prior year.
        start=start.where(~((sport.isin(['nfl','cfb'])) & (month<=2)),year-1)
        if 'season' in out.columns:
            start = out['season'].fillna(start)
        out['season'] = start.astype(int)
    return out

def season_report(predictions, min_seasons=2):
    p=add_season(predictions)
    reports=[]
    for sport,group in p.groupby('sport'):
        seasons=sorted(group.season.unique())
        for i,season in enumerate(seasons):
            if i==0:continue  # first season only warm-up
            test=group[group.season==season]
            if test.empty:continue
            for model,col in [('Elo','p_elo'),('Logistic','p_logistic'),('Blend','p_blend')]:
                m=score(test.home_win,test[col])
                reports.append({'sport':sport,'season':int(season),'model':model,'n_test':len(test),'prior_seasons':i,**m})
    return pd.DataFrame(reports,columns=['sport','season','model','n_test','prior_seasons','n','accuracy','brier','log_loss'])

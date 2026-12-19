"""Archived-data, date-batched challenger evaluation. No market or postgame features."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
from challenger.run import forecast, metrics
ROOT=Path(__file__).resolve().parents[1]
COLS=['date','home_team','away_team','home_score','away_score','neutral_site']
def load(sport, root=ROOT/'data'):
    if sport=='NBA':
        d=pd.read_csv(root/'nba_results.csv').drop_duplicates('gameId').rename(columns=dict(hometeamId='home_team',awayteamId='away_team',homeScore='home_score',awayScore='away_score')); d['neutral_site']=False
    elif sport=='NHL':
        d=pd.read_csv(root/'nhl_schedule.csv'); d=d[d.gameState.eq('OFF')].drop_duplicates('gameId').rename(columns=dict(homeTeamId='home_team',awayTeamId='away_team',homeScore='home_score',awayScore='away_score')); d['neutral_site']=False
    elif sport=='NCAAB':
        r=pd.read_csv(root/'cbb_results.csv'); away=r.WLoc.eq('A') | (r.WLoc.eq('N') & (r.WTeamID>r.LTeamID)); d=pd.DataFrame(dict(date=pd.to_datetime((r.Season-1).astype(str)+'-11-01')+pd.to_timedelta(r.DayNum,unit='D'),home_team=np.where(away,r.LTeamID,r.WTeamID),away_team=np.where(away,r.WTeamID,r.LTeamID),home_score=np.where(away,r.LScore,r.WScore),away_score=np.where(away,r.WScore,r.LScore),neutral_site=r.WLoc.eq('N')))
    elif sport=='CFB':
        d=pd.concat([pd.read_csv(f) for f in sorted(root.glob('cfb-*.csv'))]); d=d[d.completed.eq(True)&d.home_division.eq('fbs')&d.away_division.eq('fbs')].drop_duplicates('game_id').drop(columns=['home_team','away_team']).rename(columns=dict(start_date='date',home_id='home_team',away_id='away_team',home_points='home_score',away_points='away_score'))
    elif sport=='soccer':
        d=pd.concat([pd.read_csv(f) for f in sorted((root/'epl').glob('*.csv'))]).rename(columns=dict(Date='date',HomeTeam='home_team',AwayTeam='away_team',FTHG='home_score',FTAG='away_score')); d['neutral_site']=False
    else: raise ValueError(sport)
    d=d[COLS].dropna().copy(); d.date=pd.to_datetime(d.date,utc=True).dt.tz_localize(None).dt.normalize(); return d.sort_values('date')
def run():
    out=ROOT/'challenger/results/multisport'; out.mkdir(parents=True,exist_ok=True); report={}
    for sport in ['NBA','NHL','NCAAB','CFB','soccer']:
        d=load(sport); p=forecast(d); y=(p.home_score>p.away_score).astype(int); report[sport]=dict(rows=len(d),forecasts=len(p),start=str(d.date.min().date()),end=str(d.date.max().date()),challenger=metrics(y,p.p),baseline=metrics(y,p.baseline),score_mae=float((abs(p.ph-p.home_score)+abs(p.pa-p.away_score)).mean()/2)); p.to_csv(out/f'{sport}.csv',index=False)
    (out/'metrics.json').write_text(json.dumps(report,indent=2)); print(json.dumps(report,indent=2))
if __name__=='__main__': run()

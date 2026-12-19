import pandas as pd
import pytest
from qiso.sources import normalize_nfl,normalize_football_data
from qiso.seasonal import season_report
from predict import run

def test_nfl_normalization():
    d=pd.DataFrame([{'gameday':'2023-09-01','home_team':'A','away_team':'B','home_score':21,'away_score':14,'season':2023}])
    r=normalize_nfl(d)
    assert r.iloc[0].sport=='nfl' and r.iloc[0].season==2023

def test_soccer_draws_excluded():
    d=pd.DataFrame([{'Date':'10/08/2024','HomeTeam':'A','AwayTeam':'B','FTHG':2,'FTAG':2},{'Date':'11/08/2024','HomeTeam':'C','AwayTeam':'D','FTHG':1,'FTAG':0}])
    assert len(normalize_football_data(d))==1

def test_duplicate_rejected():
    d=pd.DataFrame([{'gameday':'2023-09-01','home_team':'A','away_team':'B','home_score':21,'away_score':14}]*2)
    with pytest.raises(ValueError,match='Duplicate'):normalize_nfl(d)

def test_season_backtest_without_leakage():
    dates=pd.date_range('2023-09-01',periods=24,freq='15D')
    d=pd.DataFrame([{'date':x,'sport':'nfl','home_team':f'T{i%4}','away_team':f'T{(i+1)%4}','home_score':20+(i%3),'away_score':10+(i%2)} for i,x in enumerate(dates)])
    p=run(d,min_train=5)
    r=season_report(p)
    assert not r.empty and (r.prior_seasons>=1).all()

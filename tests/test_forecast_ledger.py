import json
import pandas as pd
from forecast_ledger import audit

def test_first_pregame_only(tmp_path):
    reports=tmp_path/'reports'; reports.mkdir()
    row=dict(sport='nba',event_id='1',home_team='A',away_team='B',start_utc='2025-01-01T20:00:00Z',pregame_verified=True,p_home=.7,p_draw=0,p_away=.3)
    for i,(time,r) in enumerate([('12',row),('13',{**row,'p_home':.2,'p_away':.8}),('21',row),('11',{**row,'pregame_verified':False})]):
        (reports/f'{i}.json').write_text(json.dumps(dict(generated_at_utc=f'2025-01-01T{time}:00:00Z',forecasts=[r])))
    pd.DataFrame([dict(sport='nba',event_id='1',home_team='A',away_team='B',date='2025-01-01',home_score=100,away_score=90)]).to_csv(tmp_path/'nba.csv',index=False)
    result=audit(reports,tmp_path)
    assert result['eligible']==1 and result['rejected']==2 and result['settled']==1
    assert result['sports']['nba']['accuracy']==1

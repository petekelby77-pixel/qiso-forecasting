import pandas as pd
from challenger.residual_team import correct

def test_same_day_and_future_outcomes_do_not_change_predictions():
    d=pd.DataFrame(dict(date=['2020-01-01','2020-01-01','2020-01-02'],home_team=['A']*3,away_team=['B']*3,home_score=[1,1,1],away_score=[0,0,0],p=[.5]*3))
    a=correct(d); d.loc[0,'home_score']=-1; b=correct(d)
    assert list(a.p_residual[:2])==list(b.p_residual[:2])==[.5,.5]
    assert a.p_residual.iloc[2]>b.p_residual.iloc[2]

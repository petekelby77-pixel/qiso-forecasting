import pandas as pd
import numpy as np
from challenger.shrunk_residual import correct

def test_same_calendar_day_and_future_leakage():
    d=pd.DataFrame(dict(date=['2020-01-01 12:00','2020-01-01 18:00','2020-01-02 12:00'],home_team=['A']*3,away_team=['B']*3,home_score=[1,1,1],away_score=[0,0,0],p=[.5]*3))
    a=correct(d); d.loc[0,'home_score']=-1; b=correct(d)
    assert np.allclose(a.p_shrunk[:2],b.p_shrunk[:2]); assert a.p_shrunk.iloc[2]>b.p_shrunk.iloc[2]
    assert np.all((a.p_shrunk>0)&(a.p_shrunk<1))

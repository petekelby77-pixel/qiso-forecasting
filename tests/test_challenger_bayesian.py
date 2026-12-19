import numpy as np
import pandas as pd
from challenger.bayesian import forecast

def test_future_and_same_day_outcomes_do_not_change_forecasts():
    d=pd.DataFrame(dict(date=pd.date_range('2020-01-01',periods=205),home_team='a',away_team='b',home_score=20,away_score=10,neutral_site=False))
    d=pd.concat([d,d.iloc[[-1]].assign(home_team='c')],ignore_index=True)
    p=forecast(d); d.loc[d.date==d.date.max(),'home_score']=1000
    pd.testing.assert_frame_equal(p,forecast(d))
    assert np.isfinite(p.p_bayes).all() and p.p_bayes.between(0,1).all()

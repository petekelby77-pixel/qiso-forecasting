import pandas as pd
import numpy as np
from challenger.run import forecast

def test_same_day_and_future_scores_do_not_leak():
    df=pd.DataFrame(dict(date=pd.date_range('2020-01-01',periods=205),home_team='A',away_team='B',home_score=24,away_score=17,neutral_site=False))
    extra=df.iloc[[-3]].assign(home_team='C',away_team='D'); df=pd.concat([df,extra]); a=forecast(df); df.loc[df.date>=pd.Timestamp('2020-07-21'),'home_score']=99; b=forecast(df); cols=['ph','pa','p']; np.testing.assert_allclose(a.loc[a.date<=pd.Timestamp('2020-07-21'),cols],b.loc[b.date<=pd.Timestamp('2020-07-21'),cols]); np.testing.assert_allclose(a.p+a.p_draw+a.p_away,1)

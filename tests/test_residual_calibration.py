import pandas as pd
import numpy as np
import pytest
from residual_calibration import evaluate

def fixture():
    rng=np.random.default_rng(4); p=rng.uniform(.2,.8,400)
    return pd.DataFrame(dict(date=pd.date_range('2020-01-01',periods=400),home_team='A',away_team='B',p_blend=p,home_win=rng.binomial(1,p)))

def test_future_outcomes_do_not_change_fit():
    d=fixture(); a=evaluate(d); d.loc[200:,'home_win']=1-d.loc[200:,'home_win']; b=evaluate(d)
    assert a['intercept']==b['intercept'] and a['slope']==b['slope']
    assert a['n_test']==200

def test_duplicate_rejected():
    d=fixture()
    with pytest.raises(ValueError): evaluate(pd.concat([d,d.iloc[:1]]))

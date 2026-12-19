import pandas as pd
import pytest
from qiso.market import screen
from qiso.audit import audit
from predict import run
from test_basic import sample

def test_market_screen_flags_and_ev():
    df=pd.DataFrame([{'event_id':'e1','sport':'nba','selection':'home','p_model':.65,'p_market':.5,'decimal_odds':2.0}])
    x=screen(df)
    assert bool(x.iloc[0].research_flag)
    assert abs(x.iloc[0].ev_per_dollar-.3)<1e-10

def test_market_rejects_bad_probability():
    df=pd.DataFrame([{'event_id':'e1','sport':'nba','selection':'home','p_model':1.2,'p_market':.5,'decimal_odds':2.0}])
    with pytest.raises(ValueError):screen(df)

def test_audit_holdout():
    p=run(sample(),min_train=20)
    a=audit(p)
    assert len(a)==3
    assert set(a.n_test)=={25}

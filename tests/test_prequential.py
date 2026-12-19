import pandas as pd
import numpy as np
from challenger.prequential import online

def test_same_day_outcomes_cannot_change_predictions():
    d=pd.DataFrame(dict(date=['2020-01-01','2020-01-01','2020-01-02'],home_score=[1,1,1],away_score=[0,0,0],a=[.9]*3,b=[.1]*3)); x=online(d,['a','b']); d.loc[0,'home_score']=-1; z=online(d,['a','b']); assert np.allclose(x.p_online[:2],z.p_online[:2]); assert x.p_online.iloc[2]!=z.p_online.iloc[2]

def test_weights_normalized():
    d=pd.DataFrame(dict(date=['2020-01-01','2020-01-02'],home_score=[1,1],away_score=[0,0],a=[.9]*2,b=[.1]*2)); x=online(d,['a','b']); assert np.allclose(x.weight_a+x.weight_b,1); assert x.weight_a.iloc[1]>.5

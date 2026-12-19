import numpy as np
import pandas as pd
from challenger.window_audit import paired

def test_identical_and_direction():
    y=np.array([0,1,0,1]); dates=pd.Series(pd.date_range('2020-01-01',periods=4,freq='7D'))
    assert paired(y,y,y,dates)['cluster_ci95']==[0,0]
    assert paired(y,y,np.full(4,.5),dates)['delta_brier']==-.25

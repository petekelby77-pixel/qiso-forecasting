"""Time-split audit of prequential predictions, excluding cold-start predictions."""
import pandas as pd
from .metrics import score

def audit(predictions, holdout_fraction=.25):
    if not 0<holdout_fraction<1: raise ValueError('holdout_fraction must be in (0,1)')
    output=[]
    for sport,g in predictions.groupby('sport'):
        g=g.sort_values('date').reset_index(drop=True)
        start=max(1,int(len(g)*(1-holdout_fraction)))
        test=g.iloc[start:]
        if len(test)<5: continue
        for col in ('p_elo','p_logistic','p_blend'):
            metrics=score(test.home_win,test[col])
            output.append({'sport':sport,'model':col,'n_train_prefix':start,'n_test':len(test),**metrics})
    return pd.DataFrame(output)

"""Chronological residual calibration experiment; no market claims."""
import argparse,json
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss,log_loss

def evaluate(d):
    d=d.copy(); d['date']=pd.to_datetime(d.date,errors='raise'); d=d.sort_values('date',kind='stable')
    if d.duplicated(['date','home_team','away_team']).any(): raise ValueError('duplicate game')
    p=d.p_blend.to_numpy(); y=d.home_win.to_numpy()
    if not (np.isfinite(p).all() and ((p>0)&(p<1)).all() and np.isin(y,[0,1]).all()): raise ValueError('invalid probabilities/outcomes')
    x=np.log(p/(1-p)); dates=d.date.to_numpy(); cutoff=dates[len(d)//2]; train=dates<cutoff; test=~train
    if min(train.sum(),test.sum())<100: raise ValueError('insufficient chronological samples')
    model=LogisticRegression(C=1e3).fit(x[train,None],y[train]); q=model.predict_proba(x[test,None])[:,1]
    def metrics(a): return dict(brier=brier_score_loss(y[test],a),log_loss=log_loss(y[test],a,labels=[0,1]),bias=float(np.mean(y[test]-a)))
    return dict(n_train=int(train.sum()),n_test=int(test.sum()),cutoff=str(pd.Timestamp(cutoff).date()),raw=metrics(p[test]),calibrated=metrics(q),intercept=float(model.intercept_[0]),slope=float(model.coef_[0,0]),limitations='Retrospective experiment on archived predictions; original forecast provenance and market edge not independently verified.')
if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('csv'); args=parser.parse_args(); print(json.dumps(evaluate(pd.read_csv(args.csv)),indent=2))

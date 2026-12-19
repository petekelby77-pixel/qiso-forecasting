import numpy as np
from sklearn.metrics import brier_score_loss,log_loss,accuracy_score
def score(y,p):
    y=np.asarray(y,dtype=int);p=np.clip(np.asarray(p,dtype=float),1e-8,1-1e-8)
    if not len(y):return {'n':0}
    return {'n':int(len(y)),'brier':float(brier_score_loss(y,p)),'log_loss':float(log_loss(y,p,labels=[0,1])),'accuracy':float(accuracy_score(y,p>=.5))}
def calibration(y,p,bins=10):
    y=np.asarray(y);p=np.asarray(p);edges=np.linspace(0,1,bins+1);rows=[]
    for lo,hi in zip(edges[:-1],edges[1:]):
        mask=(p>=lo)&(p<(hi if hi<1 else hi+1e-9))
        if mask.any():rows.append({'lo':float(lo),'hi':float(hi),'count':int(mask.sum()),'predicted':float(p[mask].mean()),'observed':float(y[mask].mean())})
    return rows

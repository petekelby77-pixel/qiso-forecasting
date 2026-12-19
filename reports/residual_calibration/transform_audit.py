import pandas as pd,numpy as np,zipfile,sys
from scipy import signal,stats
z=zipfile.ZipFile(sys.argv[1]); d=pd.read_csv(z.open('reports/nflverse_multiseason/dashboard/predictions.csv')).iloc[-1856:].copy(); d['residual']=d.home_win-d.p_blend; d.to_csv('/mnt/data/qiso_actual_holdout_residuals.csv',index=False)
x=d.residual.to_numpy(); x=x-x.mean(); n=len(x)
def scores(x):
 f=np.abs(np.fft.rfft(x))[1:]**2; a=signal.correlate(x,x,mode='full')[len(x)-1:]; ac=a[1:41]/a[0]; h=np.array([np.max(np.abs(x[:len(x)//k*k].reshape(-1,k)[:,:k//2].sum(1)-x[:len(x)//k*k].reshape(-1,k)[:,k//2:].sum(1)))/np.sqrt(k) for k in [2,4,8,16,32,64]]); return np.array([f.max()/f.sum(),np.abs(ac).max(),h.max()]), (np.argmax(f)+1,np.argmax(np.abs(ac))+1,[2,4,8,16,32,64][h.argmax()])
s,loc=scores(x); rng=np.random.default_rng(42); null=np.array([scores(rng.permutation(x))[0] for _ in range(1999)]); p=(1+(null>=s).sum(0))/2000
print('n',n,'dates',d.date.min(),d.date.max(),'bias',d.residual.mean(),'brier',np.mean(d.residual**2),'scores',s,'locations',loc,'p',p,'adjusted',np.minimum(1,p*3),'period',n/loc[0])

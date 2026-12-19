"""Exploratory three-way soccer calibration and paired uncertainty; never promotes."""
import csv,json,math
from pathlib import Path
from challenger.ledger_cli import verify
from challenger.paired_uncertainty import compare

def score(rows):
    if not rows: raise ValueError('empty sample')
    for p,y in rows:
        if y not in (0,1,2) or len(p)!=3 or any(not math.isfinite(x) or not 0<=x<=1 for x in p) or abs(sum(p)-1)>1e-8: raise ValueError('invalid observation')
    n=len(rows); classes=[]
    for k in range(3):
        bins=[]
        for j in range(10):
            r=[(p[k],y==k) for p,y in rows if min(9,int(p[k]*10))==j]
            if r: bins.append({'bin':j,'n':len(r),'predicted':sum(a for a,b in r)/len(r),'observed':sum(b for a,b in r)/len(r)})
        classes.append({'class':k,'ece':sum(b['n']*abs(b['predicted']-b['observed']) for b in bins)/n,'bins':bins})
    return {'n':n,'brier':sum(sum((x-(i==y))**2 for i,x in enumerate(p)) for p,y in rows)/n,'log_loss':-sum(math.log(max(p[y],1e-15)) for p,y in rows)/n,'accuracy':sum(max(range(3),key=lambda i:p[i])==y for p,y in rows)/n,'calibration':classes}

def run(root):
    root=Path(root); folder=root/'challenger/results'; m=verify(root,folder/'prospective_freeze.json')
    with (folder/m['sports']['soccer']['source']).open() as f: rows=list(csv.DictReader(f))
    paired=[]
    for r in rows:
        h,a=float(r['home_score']),float(r['away_score']); y=0 if h>a else 1 if h==a else 2
        p=[float(r[k]) for k in ('next_home','next_draw','next_away')]; b=[float(r[k]) for k in ('p','p_draw','p_away')]
        paired.append(('|'.join(r[k] for k in ('date','home_team','away_team')),r['date']+'T00:00:00+00:00',p,b,y))
    return {'status':'exploratory_reused_archive','promotion':False,'candidate':score([(p,y) for _,_,p,b,y in paired]),'initial_challenger':score([(b,y) for _,_,p,b,y in paired]),'paired_uncertainty':compare(paired),'market_comparison':'unavailable'}
if __name__=='__main__': print(json.dumps(run(Path(__file__).resolve().parents[1]),indent=2))

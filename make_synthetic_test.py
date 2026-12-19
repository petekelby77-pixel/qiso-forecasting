"""Generate a labeled synthetic fixture ONLY for integration testing."""
import argparse
from pathlib import Path
import numpy as np,pandas as pd

def generate(path,seed=42):
    rng=np.random.default_rng(seed)
    teams=[f'SIM_TEAM_{i:02d}' for i in range(16)]
    strength={t:float(rng.normal(0,5)) for t in teams}
    rows=[]
    for season in (2022,2023,2024):
        for week in range(1,13):
            perm=rng.permutation(teams)
            for j in range(0,len(perm),2):
                home,away=perm[j],perm[j+1]
                h=round(23+strength[home]+rng.normal(0,9))
                a=round(20+strength[away]+rng.normal(0,9))
                if h==a:h+=1
                rows.append({'date':str(pd.Timestamp(f'{season}-09-01')+pd.Timedelta(days=7*(week-1))),'sport':'nfl','home_team':home,'away_team':away,'home_score':max(0,h),'away_score':max(0,a),'season':season,'neutral_site':0})
    out=Path(path);out.parent.mkdir(parents=True,exist_ok=True);pd.DataFrame(rows).to_csv(out,index=False)
    return len(rows)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',default='data/SYNTHETIC_3seasons.csv');a=p.parse_args();print('Synthetic games generated:',generate(a.output))

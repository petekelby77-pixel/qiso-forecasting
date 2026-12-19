"""Historical home-win diagnostic, not independent validation or promotion."""
import csv, json, math
from pathlib import Path
from challenger.ledger_cli import verify

def metrics(p,y):
    n=len(y)
    if not n or len(p)!=n or any(not math.isfinite(x) or not 0<=x<=1 for x in p): raise ValueError('invalid sample')
    return {'brier':sum((a-b)**2 for a,b in zip(p,y))/n,'log_loss':-sum(math.log(max(a if b else 1-a,1e-15)) for a,b in zip(p,y))/n,'accuracy':sum((a>=.5)==bool(b) for a,b in zip(p,y))/n}

def run(root):
    root=Path(root); folder=root/'challenger/results'; m=verify(root,folder/'prospective_freeze.json'); out={}
    for sport,spec in m['sports'].items():
        with (folder/spec['source']).open() as f: rows=list(csv.DictReader(f))
        if len(rows)!=spec['archive_rows']: raise ValueError('row count mismatch')
        y=[int(float(r['home_score'])>float(r['away_score'])) for r in rows]
        p=[float(r['p']) for r in rows]; b=[float(r['baseline']) for r in rows]
        if sport=='NHL': c=[float(r['p'])+.5*float(r['p_draw']) for r in rows]
        elif sport=='soccer': c=[float(r['next_home']) for r in rows]
        elif sport in ('NBA','NCAAB'): c=[(float(r['p'])+float(r['p_bayes']))/2 for r in rows]
        else: c=[float(r['p_bayes']) for r in rows]
        out[sport]={'n':len(y),'candidate':metrics(c,y),'simple':metrics(b,y),'initial_challenger':metrics(p,y)}
        if sport=='NFL': out[sport]['original_qiso']=metrics([float(r['p_blend']) for r in rows],y)
    return {'status':'exploratory_reused_archive','market_comparison':'unavailable','promotion':False,'sports':out}
if __name__=='__main__': print(json.dumps(run(Path(__file__).resolve().parents[1]),indent=2))

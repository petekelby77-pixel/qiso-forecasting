"""Freeze research candidates and historical cutoffs for future prospective evaluation."""
import hashlib,json
from pathlib import Path
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]
SOURCES={'NFL':'NFL_bayesian.csv','CFB':'CFB_bayesian.csv','NBA':'NBA_bayesian.csv','NCAAB':'NCAAB_bayesian.csv','NHL':'NHL_distribution.csv','soccer':'soccer_distribution.csv'}
def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def build(root=ROOT):
    out={}
    for sport,name in SOURCES.items():
        path=root/'challenger/results'/name; d=pd.read_csv(path); dates=pd.to_datetime(d.date,errors='raise')
        out[sport]={'archive_rows':len(d),'last_archive_date':str(dates.max().date()),'sha256':digest(path),'source':name,'candidate':{'NFL':'p_bayes','CFB':'p_bayes','NBA':'equal p/p_bayes','NCAAB':'equal p/p_bayes','NHL':'overtime corrected normal','soccer':'Skellam'}[sport]}
    return {'status':'research_only','minimum_new_forecasts':1000,'prospective_not_before':'2026-11-28T00:00:00Z','sports':out,'code_sha256':{p.name:digest(p) for p in sorted((root/'challenger').glob('*.py'))}}
def eligible(generated,start,settled,cutoff):
    try:
        g,s,e,c=map(pd.Timestamp,(generated,start,settled,cutoff))
        return all(t.tzinfo is not None for t in (g,s,e,c)) and c<=g<s<e
    except (ValueError,TypeError): return False
if __name__=='__main__':
    result=build(); (ROOT/'challenger/results/prospective_freeze.json').write_text(json.dumps(result,indent=2)); print(json.dumps(result,indent=2))

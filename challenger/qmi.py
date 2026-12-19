"""Independent, paper-only market comparison. No trading endpoints."""
import math
from datetime import datetime
from challenger.prospective_ledger import stamp

def compare(forecast, quote, *, as_of, max_age=300):
    for key in ('sport','event','selection','settlement'):
        if not forecast.get(key) or forecast[key]!=quote.get(key):
            raise ValueError('unmatched '+key)
    if forecast.get('line')!=quote.get('line') or quote.get('reviewed') is not True:
        raise ValueError('unreviewed contract or line mismatch')
    g,o,s,n=map(lambda x:datetime.fromisoformat(stamp(x)), (forecast['generated'],quote['observed'],forecast['start'],as_of))
    if not g<=o<=n<s or (n-o).total_seconds()>max_age:
        raise ValueError('stale or non-pregame observation')
    p,a=forecast['p'],quote['ask']
    if not all(math.isfinite(x) for x in (p,a)) or not 0<=p<=1 or not 0<a<1:
        raise ValueError('invalid probability or price')
    fee=quote.get('fee'); lower=forecast.get('lower')
    if fee is not None and (not math.isfinite(fee) or not 0<=fee<1-a): raise ValueError('invalid fee')
    if lower is not None and (not math.isfinite(lower) or not 0<=lower<=p): raise ValueError('invalid lower bound')
    cost=None if fee is None else a+fee
    return {'event':forecast['event'],'sport':forecast['sport'],'selection':forecast['selection'],'model_version':forecast['version'],'observed':stamp(quote['observed']),'raw_gap_pp':100*(p-a),'net_expected_roi':None if cost is None else (p-cost)/cost,'conservative_gap_pp':None if cost is None or lower is None else 100*(lower-cost),'paper_only':True,'verified_advantage':False,'research_flag':False,'reason':'Independent prospective validation required; quote and uncertainty provenance not authenticated'}

def movement(first,last):
    for k in ('provider','contract_id','sport','event','selection','settlement','line'):
        if first.get(k)!=last.get(k): raise ValueError('different contract')
    if not first.get('contract_id') or not first.get('provider') or not stamp(first['observed'])<stamp(last['observed']): raise ValueError('invalid chronology')
    if not all(math.isfinite(q['ask']) and 0<q['ask']<1 for q in (first,last)): raise ValueError('invalid ask')
    return {'ask_change_pp':100*(last['ask']-first['ask']),'status':'observed_ask_movement_not_closing_probability'}

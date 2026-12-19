"""Paired chronological block bootstrap for frozen prospective forecasts.
No promotion decision is made from this diagnostic alone.
"""
import math
import random
from collections import defaultdict
from datetime import datetime


def compare(rows, draws=2000, seed=42, block_days=7):
    if draws < 100 or block_days < 1:
        raise ValueError('invalid bootstrap settings')
    groups=defaultdict(list)
    seen=set()
    for event, start, candidate, baseline, outcome in rows:
        if event in seen: raise ValueError('duplicate event')
        seen.add(event)
        t=datetime.fromisoformat(start.replace('Z','+00:00'))
        if t.tzinfo is None or outcome not in (0,1,2): raise ValueError('invalid observation')
        for p in (candidate,baseline):
            if len(p)!=3 or not all(math.isfinite(x) and 0<=x<=1 for x in p) or abs(sum(p)-1)>1e-8: raise ValueError('invalid probabilities')
        delta=math.log(max(baseline[outcome],1e-15))-math.log(max(candidate[outcome],1e-15))
        groups[int(t.timestamp()//(86400*block_days))].append(delta)
    blocks=list(groups.values()); n=len(seen)
    if not n: return {'n':0,'status':'insufficient_data'}
    mean=sum(map(sum,blocks))/n
    result={'n':n,'blocks':len(blocks),'delta_log_loss':mean,'status':'insufficient_data','interval':None}
    if n<1000 or len(blocks)<20: return result
    rng=random.Random(seed); estimates=[]
    for _ in range(draws):
        sample=rng.choices(blocks,k=len(blocks)); estimates.append(sum(map(sum,sample))/sum(map(len,sample)))
    estimates.sort(); result.update(status='diagnostic_only',interval=[estimates[int(.025*draws)],estimates[min(draws-1,int(.975*draws))]])
    return result

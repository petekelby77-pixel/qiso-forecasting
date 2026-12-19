import json, hashlib
import pytest
from challenger.prospective_ledger import Ledger
from challenger.reconcile_snapshots import replay

def test_replay(tmp_path):
    m=tmp_path/'manifest'; m.write_text(json.dumps({'sports':{'NBA':{}},'prospective_not_before':'2026-11-28T00:00:00Z'})); l=Ledger(tmp_path/'db',m)
    l.record('NBA','1','2026-11-28T01:00:00Z','2026-11-28T02:00:00Z',[.6,0,.4])
    payload={'events':[{'id':'1','competitions':[{'date':'2026-11-28T02:00:00Z','status':{'type':{'name':'STATUS_FINAL'}},'competitors':[{'homeAway':s,'team':{'id':str(i),'displayName':s},'score':str(score)} for s,i,score in [('home',1,100),('away',2,90)]]}]}]}
    digest=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    paths=[]
    for hour in (6,5):
        p=tmp_path/f'{hour}.json'; p.write_text(json.dumps(dict(sport='nba',observed_at=f'2026-11-28T0{hour}:00:00Z',payload=payload,sha256=digest))); paths.append(p)
    assert [r['settled'] for r in replay(l,paths)]==[1,0]
    assert l.db.execute('select settled from settlements').fetchone()[0]=='2026-11-28T05:00:00+00:00'
    assert sum(r['settled'] for r in replay(l,paths))==0
    l.db.close()

def test_replay_timezone_order(tmp_path):
    m=tmp_path/'manifest'; m.write_text(json.dumps({'sports':{'NBA':{}},'prospective_not_before':'2026-11-28T00:00:00Z'})); l=Ledger(tmp_path/'db',m)
    l.record('NBA','1','2026-11-28T01:00:00Z','2026-11-28T02:00:00Z',[.6,0,.4])
    payload={'events':[{'id':'1','competitions':[{'date':'2026-11-28T02:00:00Z','status':{'type':{'name':'STATUS_FINAL'}},'competitors':[{'homeAway':s,'team':{'id':str(i),'displayName':s},'score':str(score)} for s,i,score in [('home',1,100),('away',2,90)]]}]}]}
    digest=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    paths=[]
    for i,t in enumerate(('2026-11-28T04:00:00-02:00','2026-11-28T05:00:00Z')):
        p=tmp_path/f'{i}.json'; p.write_text(json.dumps(dict(sport='nba',observed_at=t,payload=payload,sha256=digest))); paths.append(p)
    assert [r['settled'] for r in replay(l,paths)]==[1,0]
    assert l.db.execute('select settled from settlements').fetchone()[0]=='2026-11-28T05:00:00+00:00'
    l.db.close()

import json
import pandas as pd
import pytest
from challenger.prospective_ledger import Ledger
from challenger.settlement_bridge import reconcile

def test_bridge(tmp_path):
    m=tmp_path/'m.json'; m.write_text(json.dumps({'sports':{'NHL':{}},'prospective_not_before':'2026-11-28T00:00:00Z'}))
    l=Ledger(tmp_path/'db',m)
    for event in ('1','2'): l.record('NHL',event,'2026-11-28T01:00:00Z','2026-11-28T02:00:00Z',[.6,0,.4])
    f=pd.DataFrame([dict(event_id=e,sport='nhl',start_utc='2026-11-28T02:00:00Z',home_score=3,away_score=a) for e,a in [('1',2),('2',3)]])
    with pytest.raises(ValueError): reconcile(l,f,'nhl','2026-11-28T05:00:00Z')
    assert l.report()['NHL']['pending']==2
    f.loc[1,'away_score']=4
    assert reconcile(l,f,'nhl','2026-11-28T05:00:00Z')['settled']==2
    assert reconcile(l,f,'nhl','2026-11-28T05:00:00Z')['settled']==0
    assert l.report()['NHL']['settled']==2

def test_retired_version_settles(tmp_path):
    m=tmp_path/'m.json'; spec={'sports':{'NHL':{}},'prospective_not_before':'2026-11-28T00:00:00Z'}
    m.write_text(json.dumps(spec)); old=Ledger(tmp_path/'db',m)
    old.record('NHL','old','2026-11-28T01:00:00Z','2026-11-28T02:00:00Z',[.6,0,.4]); old.db.close()
    m.write_text(json.dumps(dict(spec,revision=2))); new=Ledger(tmp_path/'db',m)
    f=pd.DataFrame([dict(event_id='old',sport='nhl',start_utc='2026-11-28T02:00:00Z',home_score=3,away_score=2)])
    assert reconcile(new,f,'nhl','2026-11-28T05:00:00Z')['settled']==1
    assert new.db.execute('SELECT outcome FROM settlements').fetchall()==[(0,)]
    assert reconcile(new,f,'nhl','2026-11-28T05:00:00Z')['settled']==0

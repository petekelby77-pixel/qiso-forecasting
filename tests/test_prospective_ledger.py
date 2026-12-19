import json,sqlite3,pytest
from challenger.prospective_ledger import Ledger
@pytest.fixture
def ledger(tmp_path):
    m=tmp_path/'manifest.json'; m.write_text(json.dumps({'sports':{'NFL':{}},'prospective_not_before':'2026-11-28T00:00:00Z'})); return Ledger(tmp_path/'ledger.db',m)
def test_lifecycle(ledger):
    ledger.record('NFL','1','2026-11-28T01:00:00Z','2026-11-28T02:00:00Z',[.7,0,.3],[.5,0,.5]); assert ledger.report()['NFL']['pending']==1
    with pytest.raises(sqlite3.IntegrityError): ledger.record('NFL','1','2026-11-28T01:00:00Z','2026-11-28T02:00:00Z',[.7,0,.3])
    with pytest.raises(ValueError): ledger.settle('NFL','1','2026-11-28T01:00:00Z',0)
    ledger.settle('NFL','1','2026-11-28T03:00:00Z',0); r=ledger.report()['NFL']; assert r['paired_candidate']['brier']==pytest.approx(.18); assert r['paired_baseline']['brier']==.5
    with pytest.raises(sqlite3.IntegrityError): ledger.settle('NFL','1','2026-11-28T04:00:00Z',2)
def test_rejections(ledger):
    for g,p in [('2026-11-27T01:00:00Z',[.7,0,.3]),('2026-11-28T02:00:00Z',[.7,0,.3]),('2026-11-28T01:00:00',[.7,0,.3]),('2026-11-28T01:00:00Z',[float('nan'),0,.3])]:
        with pytest.raises(ValueError): ledger.record('NFL','1',g,'2026-11-28T02:00:00Z',p)

import json
from challenger.prospective_ledger import Ledger
from challenger.prospective_audit import audit


def test_audit_filters_unpaired_and_pending(tmp_path):
    m=tmp_path/'manifest.json'
    m.write_text(json.dumps({'sports':{'NBA':{},'NFL':{}},'prospective_not_before':'2026-01-01T00:00:00Z'}))
    l=Ledger(tmp_path/'ledger.db',m)
    for e,b in [('paired',[.5,0,.5]),('unpaired',None),('pending',[.5,0,.5])]:
        l.record('NBA',e,'2026-01-02T00:00:00Z','2026-01-03T00:00:00Z',[.6,0,.4],b)
    for e in ['paired','unpaired']: l.settle('NBA',e,'2026-01-04T00:00:00Z',0)
    r=audit(l)
    assert r['sports']['NBA']['n']==1
    assert r['sports']['NBA']['settled_without_baseline']==1
    assert r['sports']['NFL']['n']==0
    assert r['sports']['NBA']['delta_log_loss']<0
    assert r['promotion']=='not_authorized'
    l.db.close()

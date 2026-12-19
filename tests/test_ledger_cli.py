import json, pytest
from pathlib import Path
from challenger.ledger_cli import verify, ingest
from challenger.prospective_ledger import Ledger

def test_frozen_integrity():
    root=Path(__file__).resolve().parents[1]
    assert len(verify(root,root/'challenger/results/prospective_freeze.json')['sports'])==6

def test_batch(tmp_path):
    m=tmp_path/'m.json'; m.write_text(json.dumps({'sports':{'NFL':{}},'prospective_not_before':'2026-11-28T00:00:00Z'})); l=Ledger(tmp_path/'db',m)
    r=dict(kind='forecast',sport='NFL',event='a',generated='2026-11-28T01:00:00Z',start='2026-11-28T02:00:00Z',p=[.6,0,.4])
    with pytest.raises(ValueError): ingest(l,[r,{'kind':'bad'}])
    assert l.report()=={}
    ingest(l,[r,dict(kind='settlement',sport='NFL',event='a',settled='2026-11-28T04:00:00Z',outcome=0)])
    assert l.report()['NFL']['settled']==1

def test_batch_serializes_writers(tmp_path):
    import sqlite3
    m=tmp_path/'m.json'; m.write_text(json.dumps({'sports':{'NFL':{}},'prospective_not_before':'2026-11-28T00:00:00Z'}))
    l=Ledger(tmp_path/'db',m); other=Ledger(tmp_path/'db',m)
    other.db.execute('PRAGMA busy_timeout=1')
    r=dict(kind='forecast',sport='NFL',event='a',generated='2026-11-28T01:00:00Z',start='2026-11-28T02:00:00Z',p=[.6,0,.4])
    def records():
        yield r
        with pytest.raises(sqlite3.OperationalError,match='locked'):
            other.record('NFL','b',r['generated'],r['start'],r['p'])
        assert other.report()=={}
    ingest(l,records())
    other.record('NFL','b',r['generated'],r['start'],r['p'])
    assert l.report()['NFL']['pending']==2
    l.db.close(); other.db.close()

import pytest
from challenger.qmi_ledger import MarketLedger
from test_qmi import F,Q,NOW

def test_reopen_and_settle(tmp_path):
    p=tmp_path/'market.db'; l=MarketLedger(p)
    assert l.record(F,Q,as_of=NOW)
    l=MarketLedger(p)
    assert not l.record(F,Q,as_of=NOW)
    assert l.report()['pending']==1
    l.settle('kalshi','synthetic',settled='2026-11-28T14:00:00Z',result='won',source='synthetic fixture')
    assert MarketLedger(p).report()==dict(pending=0,won=1,lost=0,void=0)
    with pytest.raises(ValueError): l.record(F,Q|{'observed':NOW},as_of=NOW)

def test_conflict(tmp_path):
    l=MarketLedger(tmp_path/'m.db'); l.record(F,Q,as_of=NOW)
    with pytest.raises(ValueError): l.record(F,Q|{'ask':.61},as_of=NOW)
    with pytest.raises(ValueError): l.record(F|{'event':'other'},Q|{'event':'other','observed':NOW},as_of=NOW)
    with pytest.raises(ValueError): l.settle('kalshi','synthetic',settled=NOW,result='won',source='fixture')
    assert l.report()['pending']==1

def test_void(tmp_path):
    l=MarketLedger(tmp_path/'m.db'); l.record(F,Q,as_of=NOW)
    l.settle('kalshi','synthetic',settled='2026-11-28T14:00:00Z',result='void',source='fixture')
    assert l.report()['void']==1

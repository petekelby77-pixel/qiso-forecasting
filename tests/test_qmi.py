import pytest
from challenger.qmi import compare,movement
F=dict(sport='nba',event='synthetic',selection='home_win',settlement='full_game',generated='2026-11-28T10:00:00Z',start='2026-11-28T12:00:00Z',p=.72,lower=.65,version='test')
Q=dict(sport='nba',event='synthetic',selection='home_win',settlement='full_game',observed='2026-11-28T10:01:00Z',ask=.60,fee=.02,reviewed=True,provider='kalshi',contract_id='synthetic')
NOW='2026-11-28T10:02:00Z'
def test_comparison():
    r=compare(F,Q,as_of=NOW)
    assert r['net_expected_roi']==pytest.approx(.10/.62)
    assert r['conservative_gap_pp']==pytest.approx(3)
    assert not r['research_flag']
@pytest.mark.parametrize('change',[{'event':'other'},{'reviewed':False},{'observed':'2026-11-28T09:59:00Z'},{'ask':float('nan')},{'fee':-.01},{'line':2.5}])
def test_reject(change):
    with pytest.raises(ValueError): compare(F,Q|change,as_of=NOW)
def test_missing_fee():
    assert compare(F,Q|{'fee':None},as_of=NOW)['net_expected_roi'] is None
def test_stale():
    with pytest.raises(ValueError): compare(F,Q,as_of='2026-11-28T10:10:00Z')
def test_movement():
    assert movement(Q,Q|{'observed':NOW,'ask':.65})['ask_change_pp']==pytest.approx(5)
    with pytest.raises(ValueError): movement(Q,Q|{'observed':NOW,'contract_id':'other'})

from datetime import datetime, timezone
import pytest
from qiso.live import estimate, live_rows

def test_start_and_direction():
    assert estimate('nba',0,0,1,'12:00',.7,12)['p_home_approx'] == pytest.approx(.7)
    a=estimate('nba',90,80,4,'5:00',.5,12)
    b=estimate('nba',80,90,4,'5:00',.5,12)
    assert a['p_home_approx'] > .5 > b['p_home_approx']
    assert a['p_home_approx']+b['p_home_approx']==pytest.approx(1)
    assert not a['research_flag'] and not a['calibrated']

@pytest.mark.parametrize('period,clock',[(5,'5:00'),(4,'0:00'),(1,'13:00'),(1,'bad')])
def test_reject(period,clock):
    with pytest.raises(ValueError): estimate('nba',10,10,period,clock,.5,12)

def test_live_only():
    def event(state):
        return {'id':'1','competitions':[{'status':{'type':{'state':state},'period':2,'displayClock':'4:00'},'competitors':[{'homeAway':'home','team':{'id':'1'},'score':'20'},{'homeAway':'away','team':{'id':'2'},'score':'15'}]}]}
    rows=live_rows({'events':[event('in'),event('post'),event('pre')]},'nba',datetime.now(timezone.utc))
    assert len(rows)==1 and rows[0]['home_score']==20 and not rows[0]['source_timestamp_verified']

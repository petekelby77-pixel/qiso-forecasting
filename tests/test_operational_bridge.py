"""SYNTHETIC fixtures only: exercises the recorder/settlement/export glue, not model quality."""
import json
from datetime import date, timedelta
import pandas as pd
import prospective_recorder as pr
import settle_prospective as sp
import export_picks as ep
from challenger.prospective_ledger import Ledger

TEAMS=[str(i) for i in range(1,13)]

def synthetic_history(sport, days=120):
    rows=[]; start=date(2026,7,1); eid=0
    for d in range(days):
        day=start+timedelta(days=d)
        for k in range(0,12,2):
            h,a=TEAMS[(k+d)%12],TEAMS[(k+d+1)%12]; eid+=1
            rows.append(dict(event_id=f'syn{eid}',date=str(day),start_utc=f'{day}T20:00:00+00:00',sport=sport,home_team=h,away_team=a,
                             home_score=20+int(h)%7,away_score=17+int(a)%5,neutral_site=False,home_name='H'+h,away_name='A'+a,source='espn'))
    return pd.DataFrame(rows)

def test_candidate_shapes():
    hist=synthetic_history('nfl'); fx=pd.DataFrame([dict(date='2026-11-29',home_team='1',away_team='2',neutral_site=False)])
    for sport in ['NFL','CFB','NBA','NCAAB','NHL','soccer']:
        p=pr.candidate(sport,hist,fx)[('1','2')]
        assert len(p)==3 and abs(sum(p)-1)<1e-9 and all(0<=x<=1 for x in p)
        if sport!='soccer': assert p[1]==0

def test_record_settle_export(tmp_path, monkeypatch):
    cache=tmp_path/'cache'; cache.mkdir(); hist=synthetic_history('nba'); hist['sport']='nba'
    fixture=dict(event_id='syn-fx',date='2026-11-27',start_utc='2026-11-28T02:00:00+00:00',sport='nba',home_team='1',away_team='2',
                 home_score=None,away_score=None,neutral_site=False,home_name='Home One',away_name='Away Two',source='espn')
    pd.concat([hist,pd.DataFrame([fixture])]).to_csv(cache/'nba.csv',index=False)
    report=dict(as_of='2026-11-27',generated_at_utc='2026-11-28T01:00:00+00:00',sports={},markets=[],forecasts=[dict(
        date='2026-11-27',home_team='1',away_team='2',home_score=110.0,away_score=105.0,home_spread=-5.0,total=215.0,p_home=.6,p_draw=0.0,p_away=.4,
        sport='nba',pregame_verified=True,event_id='syn-fx',start_utc='2026-11-28T02:00:00+00:00',home_name='Home One',away_name='Away Two')])
    reports=tmp_path/'reports'; reports.mkdir(); rp=reports/'2026-11-27_x.json'; rp.write_text(json.dumps(report))
    db=tmp_path/'ledger.db'
    out=pr.record(rp,cache,db); assert out['recorded']==1 and out['rejected']==[]
    assert pr.record(rp,cache,db)['already_recorded']==1
    # settle from a synthetic captured scoreboard via the injected-fetch path of challenger.snapshot
    payload={'events':[{'id':'syn-fx','competitions':[{'date':'2026-11-28T02:00Z','status':{'type':{'name':'STATUS_FINAL'}},
        'competitors':[{'homeAway':'home','score':'101','team':{'id':'1','displayName':'Home One'}},{'homeAway':'away','score':'99','team':{'id':'2','displayName':'Away Two'}}]}]}]}
    from challenger import snapshot
    path=snapshot.capture('nba','2026-11-27',tmp_path/'snaps',fetch=lambda url: payload)
    from challenger.reconcile_snapshots import replay
    ledger=Ledger(db,pr.MANIFEST)
    try:
        # observation time is "now" (after the synthetic start) so settlement is accepted
        assert replay(ledger,[path])[0]['settled']==1
        assert ledger.report()['NBA']['settled']==1
    finally: ledger.db.close()
    e=ep.export(rp,tmp_path/'picks',db)
    picks=pd.read_csv(e['picks']); notion=pd.read_csv(e['notion_rows'])
    assert picks.loc[0,'pick']=='Home One' and picks.loc[0,'challenger_p_home']>0
    assert list(notion.columns)[:5]==['Prediction','Event','Predicted Outcome','Market Probability','Model Probability']

def test_feed_skips_malformed_and_allstar():
    from qiso.feeds import scoreboard
    good={'id':'1','competitions':[{'date':'2026-11-28T20:00Z','status':{'type':{'name':'STATUS_SCHEDULED'}},
          'competitors':[{'homeAway':'home','score':'0','team':{'id':'1','displayName':'A'}},{'homeAway':'away','score':'0','team':{'id':'2','displayName':'B'}}]}]}
    allstar={'id':'2','competitions':[dict(good['competitions'][0],type={'abbreviation':'ALLSTAR'})]}
    frame=scoreboard({'events':[{},good,allstar]},'nba')
    assert list(frame.event_id)==['1']

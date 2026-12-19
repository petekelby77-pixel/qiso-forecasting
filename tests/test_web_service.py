import threading, urllib.request, urllib.error, json
from http.server import ThreadingHTTPServer
from web_service import Handler

def test_http():
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    base='http://127.0.0.1:'+str(server.server_port)
    try:
        with urllib.request.urlopen(base+'/healthz') as r: assert json.load(r)=={'ok':True}
        with urllib.request.urlopen(base+'/api/status') as r:
            s=json.load(r); assert len(s['sports'])==6 and s['live_feed']=='not_connected'
        with urllib.request.urlopen(base+'/') as r: assert b'Rock City Read' in r.read()
        try: urllib.request.urlopen(base+'/requirements.txt')
        except urllib.error.HTTPError as e: assert e.code==404
        else: raise AssertionError('unexpected file exposure')
    finally: server.shutdown(); server.server_close(); thread.join()

def test_read_only_ledger(tmp_path):
    from web_service import ledger_status, MANIFEST
    from challenger.prospective_ledger import Ledger
    p=tmp_path/'paper.sqlite'
    assert ledger_status(p,MANIFEST)['state']=='unavailable'
    assert not p.exists()
    ledger=Ledger(p,MANIFEST)
    ledger.record('NBA','synthetic-test','2026-11-28T01:00:00Z','2026-11-28T02:00:00Z',[.6,0,.4],[.5,0,.5])
    ledger.settle('NBA','synthetic-test','2026-11-28T04:00:00Z',0)
    ledger.db.close()
    before=p.read_bytes()
    result=ledger_status(p,MANIFEST)
    assert result['state']=='available'
    assert result['sports']['NBA']['settled']==1
    assert result['sports']['NBA']['paired_candidate']['n']==1
    assert p.read_bytes()==before

def test_market_status(tmp_path, monkeypatch):
    from web_service import market_status, status, page
    from challenger.qmi_ledger import MarketLedger
    from test_qmi import F,Q,NOW
    p=tmp_path/'qmi.sqlite'
    assert market_status(None)=={'state':'not_configured'}
    assert market_status(p)=={'state':'unavailable'}
    assert not p.exists()
    ledger=MarketLedger(p)
    assert market_status(p)['observations']==0
    ledger.record(F,Q,as_of=NOW)
    before=p.read_bytes()
    monkeypatch.setenv('QMI_LEDGER_PATH',str(p))
    s=status(); m=s['market_status']
    assert m['contracts']['pending']==1 and m['observations']==1
    assert m['latest_observed'] and not m['verified_advantage']
    assert 'QMI market ledger' in page(s) and 'synthetic' not in page(s)
    assert p.read_bytes()==before
    ledger.settle('kalshi','synthetic',settled='2026-11-28T14:00:00Z',result='won',source='fixture')
    assert market_status(p)['contracts']['won']==1

def test_market_status_wrong_schema(tmp_path):
    import sqlite3
    from web_service import market_status
    p=tmp_path/'wrong.db'
    with sqlite3.connect(p) as db: db.execute('CREATE TABLE unrelated(x)')
    assert market_status(p)=={'state':'unavailable'}


def test_daily_route(tmp_path, monkeypatch):
    import web_service
    monkeypatch.setattr(web_service, 'DAILY', tmp_path)
    assert web_service.latest_daily() is None
    (tmp_path/'2026-11-27_a.html').write_text('<p>old</p>')
    (tmp_path/'2026-11-28_b.html').write_text('<p>new synthetic report</p>')
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{server.server_port}/daily') as r: assert b'new synthetic report' in r.read()
    finally: server.shutdown(); server.server_close(); thread.join()


def test_live_board_and_api_live(tmp_path, monkeypatch):
    """SYNTHETIC files: /daily prefers the live board, /daily/report the newest model report."""
    import web_service
    monkeypatch.setattr(web_service, 'DAILY', tmp_path); monkeypatch.setattr(web_service, 'LIVE', tmp_path)
    (tmp_path/'2026-11-28_b.html').write_text('model report')
    (tmp_path/'live_board.html').write_text('synthetic live board')
    (tmp_path/'live_status.json').write_text('{"games": [{"state": "in"}]}')
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    base=f'http://127.0.0.1:{server.server_port}'
    try:
        with urllib.request.urlopen(base+'/daily') as r: assert b'synthetic live board' in r.read()
        with urllib.request.urlopen(base+'/daily/report') as r: assert b'model report' in r.read()
        with urllib.request.urlopen(base+'/api/live') as r: assert json.load(r)['live_status']['games'][0]['state']=='in'
    finally: server.shutdown(); server.server_close(); thread.join()

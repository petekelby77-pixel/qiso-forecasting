import json
from pathlib import Path
import run_public_backtests as r

def test_failure_is_reported_without_fake_data(tmp_path,monkeypatch):
    def fail(*args,**kwargs):raise OSError('network unavailable')
    monkeypatch.setattr(r,'ingest',fail)
    status=r.execute(str(tmp_path),sources=['nflverse'])
    assert status[0]['status']=='error'
    assert 'network unavailable' in status[0]['error']
    assert (tmp_path/'download_status.json').exists()
    assert not (tmp_path/'raw'/'nflverse.csv').exists()

def test_require_success_fails_closed(tmp_path,monkeypatch):
    monkeypatch.setattr(r,'ingest',lambda *args,**kwargs: (_ for _ in ()).throw(OSError('offline')))
    try:r.execute(str(tmp_path),sources=['nflverse'],require_success=True)
    except RuntimeError as e:assert 'No successful multi-season backtest' in str(e)
    else:raise AssertionError('must fail without verified backtest')

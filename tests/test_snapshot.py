import json
import pytest
from challenger.snapshot import capture,load

def test_snapshot(tmp_path):
    p=capture('nba','2026-11-27',tmp_path,fetch=lambda url:{'events':[]})
    frame,observed=load(p); assert frame.empty and observed.endswith('+00:00')
    e=json.loads(p.read_text()); e['payload']['events'].append({}); p.write_text(json.dumps(e))
    with pytest.raises(ValueError,match='digest'): load(p)

def test_failure(tmp_path):
    def fail(url): raise OSError('offline')
    with pytest.raises(OSError): capture('nba','2026-11-27',tmp_path,fetch=fail)
    assert not list(tmp_path.iterdir())

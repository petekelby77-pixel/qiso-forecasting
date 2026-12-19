from challenger.paired_uncertainty import compare
from datetime import datetime,timedelta,timezone
import pytest

def test_paired_uncertainty():
    t=datetime(2020,1,1,tzinfo=timezone.utc)
    rows=[(str(i),(t+timedelta(days=i//5)).isoformat(),[.7,.2,.1],[.5,.4,.1],0) for i in range(1000)]
    assert compare(rows[:50])['interval'] is None
    r=compare(rows,draws=100)
    assert r['status']=='diagnostic_only' and r['interval'][1]<0
    assert compare(rows,draws=100)==r
    with pytest.raises(ValueError): compare(rows+[rows[0]])

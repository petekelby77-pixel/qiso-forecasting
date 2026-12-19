import pandas as pd
import pytest
from challenger.feed_audit import audit

def test_cache_not_live():
    d=pd.DataFrame(dict(event_id=['a','b'],start_utc=['2026-11-26T00:00Z','2026-11-28T00:00Z'],home_score=[2,None],away_score=[1,None]))
    r=audit(d,'2026-11-27T00:00Z'); assert r['completed']==1 and r['upcoming_cached']==1 and not r['live_verified']
    with pytest.raises(ValueError): audit(d,'2026-11-25T00:00Z')
    with pytest.raises(ValueError): audit(pd.concat([d,d]),'2026-11-27T00:00Z')

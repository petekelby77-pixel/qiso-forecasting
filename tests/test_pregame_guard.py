from datetime import datetime, timezone
import pandas as pd
from daily_qiso import future_only

def test_started_and_missing_kickoffs_excluded():
    now = datetime(2026, 11, 25, 23, 44, tzinfo=timezone.utc)
    fixtures = pd.DataFrame({'start_utc':['2026-11-25T23:43:00Z','2026-11-25T23:44:00Z','2026-11-26T00:00:00Z',None,'bad',
                                          '2026-11-26T00:00:00','2026-11-25T17:00:00-07:00']})
    assert list(future_only(fixtures, now).index) == [2, 6]
    assert future_only(pd.DataFrame({'team':['A']}), now).empty

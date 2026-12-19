from qiso.closing import closing_comparisons
from test_sportsbook import run
import pytest

def pairs(tmp_path, close='2026-11-25T20:50:00+00:00', start='2026-11-25T21:00:00+00:00', line='-3.5'):
    return [run(tmp_path,start_utc=start)[0],run(tmp_path,start_utc=start,selection='away',line='3.5')[0],run(tmp_path,start_utc=start,observed_utc=close,line=line,american_odds='-150')[0],run(tmp_path,start_utc=start,observed_utc=close,selection='away',line=str(-float(line)),american_odds='150')[0]]

def test_close(tmp_path):
    r=closing_comparisons(pairs(tmp_path))[0]
    assert r['probability_change_pp']['home']==pytest.approx(10)
    assert r['minutes_before_start']==10 and not r['executable']

def test_stale(tmp_path):
    assert not closing_comparisons(pairs(tmp_path,close='2026-11-25T20:30:00+00:00'))

def test_changed_line(tmp_path):
    assert not closing_comparisons(pairs(tmp_path,line='-4.5'))

from pathlib import Path
import pytest
from challenger.calibration_audit import score,run

def test_perfect_and_invalid():
    s=score([([1,0,0],0),([0,1,0],1),([0,0,1],2)])
    assert s['brier']==s['log_loss']==0 and s['accuracy']==1
    assert all(c['ece']==0 for c in s['calibration'])
    with pytest.raises(ValueError): score([([.5,.5,.5],0)])

def test_archive():
    r=run(Path(__file__).resolve().parents[1]); assert r['candidate']['n']==939 and not r['promotion']; assert r['paired_uncertainty']['status']=='insufficient_data'

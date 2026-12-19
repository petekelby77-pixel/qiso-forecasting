from pathlib import Path
from challenger.superiority import run, metrics

def test_archive_comparison():
    r=run(Path(__file__).resolve().parents[1]); assert not r['promotion']; assert sum(x['n'] for x in r['sports'].values())==41774
    assert metrics([1,0],[1,0])['brier']==0
    assert 'original_qiso' in r['sports']['NFL']

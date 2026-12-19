import json
from static_dashboard import export

def test_public_export(tmp_path):
    export(tmp_path)
    assert {p.name for p in tmp_path.iterdir()}=={'index.html','status.json'}
    s=json.loads((tmp_path/'status.json').read_text())
    assert len(s['sports'])==6 and s['live_feed']=='not_connected'
    assert all(set(v)=={'historical_rows','last_archive_date','candidate'} for v in s['sports'].values())
    assert 'Rock City Read' in (tmp_path/'index.html').read_text()

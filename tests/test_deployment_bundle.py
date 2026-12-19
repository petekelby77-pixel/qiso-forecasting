import os, subprocess, sys, zipfile
from pathlib import Path
from deployment_bundle import build

def test_isolated_bundle(tmp_path):
    archive=tmp_path/'deploy.zip'; build(Path(__file__).resolve().parents[1],archive)
    dest=tmp_path/'isolated'
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        assert not any(n.startswith(('data/','outputs/','reports/')) for n in z.namelist())
        z.extractall(dest)
    result=subprocess.run([sys.executable,'-c','from web_service import status; assert len(status()["sports"]) == 6'],cwd=dest,env={**os.environ,'PYTHONPATH':''},capture_output=True,text=True)
    assert result.returncode==0,result.stderr

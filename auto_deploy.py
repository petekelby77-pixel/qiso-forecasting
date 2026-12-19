"""Automated Deployment, Rollback & Plain-English Failure Alerts for QISO.

Workflow:
  1. Runs the full pytest test suite BEFORE restarting the server.
  2. If tests fail -> blocks deploy and writes a plain-English spoken failure alert to
     logs/deploy_alerts.json.
  3. If tests pass -> restarts the port 8742 server and verifies live health endpoints
     (/healthz, /, /daily, /api/live, /api/voice).
  4. If any health check fails -> automatically rolls back to last_known_good commit SHA,
     restarts the server, verifies health, and logs a plain-English rollback alert.
  5. If healthy -> updates logs/last_known_good.json with the new commit SHA.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
DEFAULT_LKG_PATH = ROOT / 'logs/last_known_good.json'
DEFAULT_DEPLOY_ALERTS = ROOT / 'logs/deploy_alerts.json'
DEFAULT_ENDPOINTS = ('/healthz', '/', '/daily', '/api/live', '/api/voice?q=server+status')


def _git_head(root: Path = ROOT) -> str:
    res = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=str(root), capture_output=True, text=True)
    return res.stdout.strip() if res.returncode == 0 else 'unknown'


def _run_pytest(root: Path = ROOT) -> Tuple[bool, str]:
    py = root / '.venv/bin/pytest'
    cmd = [str(py) if py.exists() else 'pytest', '-q']
    res = subprocess.run(cmd, cwd=str(root), capture_output=True, text=True)
    summary = (res.stdout.strip().splitlines()[-1] if res.stdout.strip() else res.stderr.strip())
    return res.returncode == 0, summary


def _restart_server(port: int = 8742, root: Path = ROOT) -> Tuple[bool, str]:
    res = subprocess.run(['bash', str(root / 'ensure_web.sh')], cwd=str(root), capture_output=True, text=True)
    return res.returncode == 0, (res.stdout.strip() or res.stderr.strip())


def _check_endpoints(port: int = 8742, endpoints: Tuple[str, ...] = DEFAULT_ENDPOINTS) -> Tuple[bool, str]:
    for ep in endpoints:
        try:
            with urlopen(f'http://127.0.0.1:{port}{ep}', timeout=5) as resp:
                if resp.status != 200:
                    return False, f'{ep} returned HTTP {resp.status}'
        except Exception as exc:
            return False, f'{ep} failed: {type(exc).__name__}'
    return True, 'all endpoints healthy'


def _git_rollback(sha: str, root: Path = ROOT) -> Tuple[bool, str]:
    res = subprocess.run(['git', 'checkout', sha], cwd=str(root), capture_output=True, text=True)
    return res.returncode == 0, (res.stdout.strip() or res.stderr.strip())


def write_deploy_alert(alert: Dict[str, Any], path: Path = DEFAULT_DEPLOY_ALERTS) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    existing: List[Dict[str, Any]] = []
    if p.exists():
        try:
            existing = json.loads(p.read_text(encoding='utf-8'))
        except Exception:
            existing = []
    existing.append(alert)
    p.write_text(json.dumps(existing, indent=2), encoding='utf-8')


def deploy(
    port: int = 8742,
    lkg_path: Path = DEFAULT_LKG_PATH,
    alerts_path: Path = DEFAULT_DEPLOY_ALERTS,
    test_fn: Callable[[], Tuple[bool, str]] = _run_pytest,
    restart_fn: Callable[[int], Tuple[bool, str]] = _restart_server,
    health_fn: Callable[[int], Tuple[bool, str]] = _check_endpoints,
    rollback_fn: Callable[[str], Tuple[bool, str]] = _git_rollback,
    head_fn: Callable[[], str] = _git_head,
) -> Dict[str, Any]:
    ts = datetime.now(timezone.utc).isoformat()
    current_sha = head_fn()
    prev_lkg = None
    if Path(lkg_path).exists():
        try:
            prev_lkg = json.loads(Path(lkg_path).read_text(encoding='utf-8')).get('commit_sha')
        except Exception:
            prev_lkg = None

    # Step 1: Run full test suite BEFORE touching server
    tests_ok, test_summary = test_fn()
    if not tests_ok:
        alert = {
            'timestamp_utc': ts,
            'status': 'blocked_test_failure',
            'commit_sha': current_sha,
            'detail': test_summary,
            'spoken_alert': f"Deploy blocked: the test suite failed before restarting the server. Details: {test_summary}. Your live server was not touched.",
        }
        write_deploy_alert(alert, alerts_path)
        return alert

    # Step 2: Restart server and verify live health
    restarted, restart_msg = restart_fn(port)
    healthy, health_msg = health_fn(port) if restarted else (False, f'restart failed: {restart_msg}')

    if healthy:
        Path(lkg_path).parent.mkdir(parents=True, exist_ok=True)
        Path(lkg_path).write_text(json.dumps({'commit_sha': current_sha, 'verified_at_utc': ts, 'test_summary': test_summary}, indent=2), encoding='utf-8')
        return {
            'timestamp_utc': ts,
            'status': 'deployed',
            'commit_sha': current_sha,
            'test_summary': test_summary,
            'health': health_msg,
            'spoken_alert': f"Deploy succeeded on commit {current_sha[:7]}. All tests passed and the server is healthy.",
        }

    # Step 3: Health check failed -> automatic rollback to last_known_good
    rb_ok, rb_msg = (rollback_fn(prev_lkg) if prev_lkg else (False, 'no last_known_good recorded'))
    rb_restart_ok, _ = restart_fn(port) if rb_ok else (False, '')
    rb_healthy, _ = health_fn(port) if rb_restart_ok else (False, '')
    alert = {
        'timestamp_utc': ts,
        'status': 'rolled_back' if rb_healthy else 'rollback_failed',
        'failed_commit_sha': current_sha,
        'rolled_back_to': prev_lkg,
        'health_failure': health_msg,
        'rollback_detail': rb_msg,
        'spoken_alert': (
            f"Deploy health check failed ({health_msg}), so QISO automatically rolled back to the last good version and the server is healthy again."
            if rb_healthy
            else f"Deploy health check failed ({health_msg}) and automatic rollback needs your attention."
        ),
    }
    write_deploy_alert(alert, alerts_path)
    return alert


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--port', type=int, default=8742)
    a = p.parse_args()
    res = deploy(port=a.port)
    print(json.dumps(res, indent=2))
    if res['status'] != 'deployed':
        raise SystemExit(1)


if __name__ == '__main__':
    main()

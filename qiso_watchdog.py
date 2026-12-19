"""QISO Web Server Watchdog (Port 8742).

Health-checks the QISO web server on http://127.0.0.1:<port>/healthz and /api/live,
automatically restarts web_service.py if down or unhealthy (never touching other services),
and logs every restart with ISO timestamp and reason to logs/watchdog.log and
logs/watchdog_events.jsonl.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, Tuple
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
DEFAULT_PORT = 8742
DEFAULT_LOG = ROOT / 'logs/watchdog.log'
DEFAULT_EVENTS = ROOT / 'logs/watchdog_events.jsonl'
DEFAULT_PIDFILE = ROOT / 'logs/watchdog.pid'


def default_health_check(port: int = DEFAULT_PORT, timeout: float = 5.0) -> Tuple[bool, str]:
    try:
        with urlopen(f'http://127.0.0.1:{port}/healthz', timeout=timeout) as resp:
            body = resp.read().decode('utf-8', errors='replace')
            data = json.loads(body)
            if resp.status != 200 or not data.get('ok'):
                return False, f'healthz_unhealthy: status={resp.status}'
    except Exception as exc:
        return False, f'healthz_error: {type(exc).__name__}: {exc}'
    try:
        with urlopen(f'http://127.0.0.1:{port}/api/live', timeout=timeout) as resp:
            if resp.status != 200:
                return False, f'api_live_unhealthy: status={resp.status}'
    except Exception as exc:
        return False, f'api_live_error: {type(exc).__name__}: {exc}'
    return True, 'ok'


def default_restart(port: int = DEFAULT_PORT, root: Path = ROOT) -> Tuple[bool, str]:
    script = root / 'ensure_web.sh'
    env = dict(os.environ, PORT=str(port))
    try:
        res = subprocess.run(
            ['bash', str(script)],
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
            timeout=25,
        )
        msg = (res.stdout.strip() or res.stderr.strip() or f'exit={res.returncode}')
        return res.returncode == 0, msg
    except Exception as exc:
        return False, f'restart_exception: {type(exc).__name__}: {exc}'


class Watchdog:
    def __init__(
        self,
        port: int = DEFAULT_PORT,
        log_path: Path = DEFAULT_LOG,
        events_path: Path = DEFAULT_EVENTS,
        health_fn: Callable[[int], Tuple[bool, str]] = default_health_check,
        restart_fn: Callable[[int], Tuple[bool, str]] = default_restart,
        clock_fn: Callable[[], str] = lambda: datetime.now(timezone.utc).isoformat(),
    ):
        self.port = int(port)
        self.log_path = Path(log_path)
        self.events_path = Path(events_path)
        self.health_fn = health_fn
        self.restart_fn = restart_fn
        self.clock_fn = clock_fn
        self.restart_count = 0

    def _log(self, event: Dict[str, object]) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.events_path.parent.mkdir(parents=True, exist_ok=True)
        line = f"[{event['timestamp_utc']}] port={event['port']} status={event['status']} reason={event['reason']}"
        if event.get('restart_result'):
            line += f" restart={event['restart_result']}"
        with self.log_path.open('a', encoding='utf-8') as f:
            f.write(line + '\n')
        with self.events_path.open('a', encoding='utf-8') as f:
            f.write(json.dumps(event) + '\n')

    def check_once(self) -> Dict[str, object]:
        ts = self.clock_fn()
        ok, reason = self.health_fn(self.port)
        if ok:
            return {'timestamp_utc': ts, 'port': self.port, 'status': 'healthy', 'reason': reason, 'restarted': False}
        restarted, restart_msg = self.restart_fn(self.port)
        if restarted:
            self.restart_count += 1
        event = {
            'timestamp_utc': ts,
            'port': self.port,
            'status': 'restarted' if restarted else 'restart_failed',
            'reason': reason,
            'restarted': restarted,
            'restart_result': restart_msg,
            'restart_count': self.restart_count,
        }
        self._log(event)
        return event

    def run_forever(self, interval_sec: float = 30.0) -> None:
        while True:
            self.check_once()
            time.sleep(interval_sec)


def read_watchdog_stats(events_path: Path = DEFAULT_EVENTS) -> Dict[str, object]:
    p = Path(events_path)
    if not p.exists():
        return {'total_restarts': 0, 'last_event': None}
    events = []
    for line in p.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except Exception:
            continue
    restarts = sum(1 for e in events if e.get('restarted'))
    return {'total_restarts': restarts, 'last_event': events[-1] if events else None}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--port', type=int, default=DEFAULT_PORT)
    p.add_argument('--interval', type=float, default=30.0)
    p.add_argument('--once', action='store_true', help='Run one health check and exit')
    a = p.parse_args()
    wd = Watchdog(port=a.port)
    if a.once:
        print(json.dumps(wd.check_once(), indent=2))
        return
    DEFAULT_PIDFILE.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_PIDFILE.write_text(str(os.getpid()))
    wd.run_forever(interval_sec=a.interval)


if __name__ == '__main__':
    main()

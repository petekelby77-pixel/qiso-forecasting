#!/usr/bin/env python3
"""Merge the live Render Human Intuition log into data/human_intuition.json before deploying.

Usage: python3 scripts/sync_intuition_from_live.py
The merge is additive: entries missing from the live site (for example after a wipe) are kept locally.
On any fetch or validation error, the local file is left unchanged and the command exits non-zero.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_URL = 'https://qiso-forecasting.onrender.com/api/intuition/export'
GRADES = {'WIN', 'LOSS', 'PUSH', 'PENDING', 'CASHED_OUT'}
GRADE_FIELDS = ('grade', 'graded_at', 'grade_source', 'final_score', 'model_grade')


def default_path() -> Path:
    return Path(os.environ.get('QISO_INTUITION_LOG') or (ROOT / 'data' / 'human_intuition.json'))


def fetch(url: str, attempts: int = 3, timeout: int = 40):
    last = None
    for attempt in range(attempts):
        try:
            req = urllib.request.Request(url, headers={'Accept': 'application/json', 'Cache-Control': 'no-cache',
                                                       'User-Agent': 'qiso-intuition-sync'})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status != 200:
                    raise ValueError(f'HTTP {resp.status}')
                return json.loads(resp.read().decode('utf-8'))
        except Exception as exc:
            last = exc
            if attempt + 1 < attempts:
                time.sleep(3 * (attempt + 1))
    raise RuntimeError(f'could not fetch live intuition log: {last}')


def validate_entries(entries, source: str):
    if not isinstance(entries, list):
        raise ValueError(f'{source}: entries list required')
    for e in entries:
        if not isinstance(e, dict):
            raise ValueError(f'{source}: entry is not an object')
        if e.get('grade', 'PENDING') not in GRADES:
            raise ValueError(f'{source}: invalid grade {e.get("grade")!r}')
    return entries


def entry_id(e) -> str:
    if e.get('id'):
        return str(e['id'])
    raw = json.dumps(e, sort_keys=True, ensure_ascii=False).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()[:12]


def timestamp(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def take_live_grade(local, live) -> bool:
    lg = local.get('grade', 'PENDING')
    rg = live.get('grade', 'PENDING')
    if rg == 'PENDING':
        # Never discard a recorded result in favor of a pending copy.
        return False
    if lg == 'PENDING':
        return True
    lt, rt = timestamp(local.get('graded_at')), timestamp(live.get('graded_at'))
    if lt and rt:
        return rt >= lt
    if rt and not lt:
        return True
    if lt and not rt:
        return False
    return True


def merge(local, live):
    entries = copy.deepcopy(local)
    index = {}
    for i, e in enumerate(entries):
        index.setdefault(entry_id(e), i)
    added = updated = 0
    for raw in live:
        incoming = copy.deepcopy(raw)
        eid = entry_id(incoming)
        if not incoming.get('id'):
            incoming['id'] = eid
        if eid not in index:
            index[eid] = len(entries)
            entries.append(incoming)
            added += 1
            continue
        current = entries[index[eid]]
        combined = copy.deepcopy(current)
        for key, value in incoming.items():
            if key not in combined:
                combined[key] = value
        if take_live_grade(current, incoming):
            for key in GRADE_FIELDS:
                if key in incoming:
                    combined[key] = incoming[key]
                elif key in combined and current.get('grade') != incoming.get('grade'):
                    del combined[key]
        if combined != current:
            entries[index[eid]] = combined
            updated += 1
    return entries, added, updated


def sync(path: Path, payload):
    if not isinstance(payload, dict) or payload.get('kind') != 'qiso-human-intuition-backup':
        raise ValueError('live response is not a QISO Human Intuition backup')
    live = validate_entries(payload.get('entries'), 'live')
    if 'count' in payload and payload['count'] != len(live):
        raise ValueError('live export count does not match its entries')

    exists = path.is_file()
    if exists:
        doc = json.loads(path.read_text(encoding='utf-8'))
        if isinstance(doc, list):
            doc = {'version': 1, 'entries': doc}
        if not isinstance(doc, dict):
            raise ValueError(f'{path}: invalid local log')
        local = validate_entries(doc.get('entries'), str(path))
    else:
        doc = {'version': 1, 'entries': []}
        local = []

    entries, added, updated = merge(local, live)
    changed = bool(added or updated or not exists)
    if isinstance(payload.get('last_auto_grade'), dict):
        remote = payload['last_auto_grade']
        current = doc.get('last_auto_grade')
        rt = timestamp(remote.get('ran_at'))
        lt = timestamp(current.get('ran_at')) if isinstance(current, dict) else None
        if current is None or (rt and (lt is None or rt > lt)):
            if current != remote:
                doc['last_auto_grade'] = remote
                changed = True
    if changed:
        doc['version'] = 1
        doc['entries'] = entries
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=path.name + '.', suffix='.tmp', dir=str(path.parent))
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as fh:
                fh.write(json.dumps(doc, indent=2, ensure_ascii=False))
            os.chmod(tmp, (path.stat().st_mode & 0o777) if exists else 0o644)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    return {'added': added, 'updated': updated, 'count': len(entries), 'live_count': len(live)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default=DEFAULT_URL)
    parser.add_argument('--path', type=Path, default=None, help='local log path (default: data/human_intuition.json)')
    args = parser.parse_args()
    path = args.path or default_path()
    try:
        result = sync(path, fetch(args.url))
    except Exception as exc:
        print(f'Human Intuition sync failed; do not deploy until it succeeds: {exc}', file=sys.stderr)
        return 1
    print('Human Intuition sync: {added} added, {updated} updated, {count} total ({live_count} live)'.format(**result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

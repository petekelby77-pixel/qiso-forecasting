"""Record and display the status of the daily QISO refresh."""
from __future__ import annotations

import argparse
import collections
import html
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from qiso.daily_changes import PT, locked, pt_label, read_json, write_json, now_utc

ROOT = Path(__file__).resolve().parents[1]
STALE_HOURS = 26


def _unique(items):
    out = []
    for x in items or []:
        x = str(x)
        if x and x not in out:
            out.append(x)
    return out


def _path(root):
    return Path(root) / 'data/run_status.json'


def _load(root):
    d = read_json(_path(root))
    return d if isinstance(d, dict) else {}


def _count(v):
    if isinstance(v, (list, dict)):
        return len(v)
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float)):
        return int(v)
    return 1 if v else 0


def feed_warnings(feeds):
    out = []
    if not isinstance(feeds, dict):
        return out
    for sp, values in feeds.items():
        if not isinstance(values, dict):
            continue
        for name, value in values.items():
            v = str(value or '').strip()
            low = v.lower()
            if low.startswith('ok'):
                continue
            if name == 'the_odds_api' and low.startswith('skipped') and 'not set' in low:
                continue
            if 'not published by espn' in low:
                continue
            out.append(f'{str(sp).upper()} {name.replace("_", " ")}: {v or "unavailable"}')
    return out


def audit_warnings(day, root=ROOT):
    root = Path(root)
    aud = root / 'reports/daily/audits'
    out = []
    settlement = aud / f'prospective-settlement-{day}.json'
    d = read_json(settlement)
    if not isinstance(d, dict):
        d = {}
    skipped = d.get('skipped')
    n = _count(skipped)
    if n:
        reasons = collections.Counter()
        if isinstance(skipped, list):
            for x in skipped:
                if isinstance(x, (list, tuple)) and len(x) > 1:
                    reasons[str(x[1])] += 1
                elif isinstance(x, dict):
                    reasons[str(x.get('reason') or 'unspecified')] += 1
        detail = ', '.join(f'{k}: {v}' for k, v in reasons.most_common(3))
        out.append(f'{n} settlement{"s" if n != 1 else ""} skipped' + (f' ({detail})' if detail else ''))
    if _count(d.get('capture_errors')):
        out.append(f'{_count(d.get("capture_errors"))} settlement capture errors')

    live = read_json(aud / f'live-feeds-{day}.json')
    if isinstance(live, dict):
        out += feed_warnings(live.get('feeds'))
    opening = read_json(aud / f'opening-snapshots-{day}.json')
    if isinstance(opening, dict):
        if _count(opening.get('feed_errors')):
            out.append(f'Opening-line feed: {_count(opening.get("feed_errors"))} errors')
        if opening.get('model_error'):
            out.append('Opening-line model error')
    kalshi = read_json(aud / f'kalshi-proposals-{day}.json')
    if isinstance(kalshi, dict) and _count(kalshi.get('errors')):
        out.append(f'Kalshi read-only feed: {_count(kalshi.get("errors"))} errors')

    log = root / 'logs' / f'run_daily-{day}.log'
    if log.is_file():
        try:
            text = log.read_text(encoding='utf-8', errors='replace')
        except OSError:
            text = ''
        if 'ParserError' in text or re.search(r'(?i)(corrupt(?:ed)?|repaired).{0,80}(file|csv|json|history)|(?:file|csv|json|history).{0,80}(corrupt(?:ed)?|repaired)', text):
            if 'odds_history.csv' in text or ('ParserError' in text and 'live_update.py' in text):
                out.append('Odds history file was corrupted during an earlier attempt today')
            else:
                out.append("Today's run log reports a corrupted or repaired file")
    return _unique(out)


def refresh_issues(day, out, root=ROOT):
    root = Path(root)
    errors, warnings = [], []
    picks = root / 'reports/daily/picks' / f'picks-{day}.csv'
    if not picks.is_file():
        errors.append(f'No picks file for {day}')
    for step, value in (out or {}).items():
        if isinstance(value, str) and value.startswith('failed:'):
            msg = f'{step}: {value[len("failed:"):].strip()}'
            if step in ('board', 'v2'):
                errors.append(msg)
            else:
                warnings.append(msg)
        elif isinstance(value, dict) and value.get('ok') is False:
            warnings.append(f'{step}: {value.get("reason") or "failed"}')
    splits = (out or {}).get('splits')
    if isinstance(splits, dict):
        for sp, value in (splits.get('status') or {}).items():
            if not str(value).lower().startswith('ok'):
                warnings.append(f'{str(sp).upper()} betting splits: {value}')
    feeds = read_json(root / 'data/live/feeds_status.json')
    if isinstance(feeds, dict):
        observed = feeds.get('observed_utc')
        day_of_feed = ''
        try:
            day_of_feed = datetime.fromisoformat(str(observed).replace('Z', '+00:00')).astimezone(PT).date().isoformat()
        except ValueError:
            pass
        if day_of_feed == day:
            warnings += feed_warnings(feeds.get('feeds'))
    warnings += audit_warnings(day, root)
    return _unique(errors), _unique(warnings)


def _finish(d, now=None):
    now = now or now_utc()
    d['errors'] = _unique(d.get('errors'))
    d['warnings'] = _unique(d.get('warnings'))
    d['status'] = 'failed' if d['errors'] else ('warning' if d['warnings'] else 'ok')
    d['success'] = d['status'] != 'failed'
    d['finished_at_utc'] = now
    d['finished_at_pt'] = pt_label(now)
    if d['success']:
        d['last_success_at_utc'] = now
    return d


def start_daily(day, root=ROOT):
    with locked(root):
        old = _load(root)
        d = {
            'version': 1, 'day': day, 'source': 'run_daily',
            'started_at_utc': now_utc(), 'status': 'running',
            'steps_failed': [], 'errors': [], 'warnings': [],
            'last_success_at_utc': old.get('last_success_at_utc'),
            'previous_status': old.get('status'),
        }
        if old.get('day') == day:
            d['earlier_warnings'] = [w for w in old.get('warnings', []) if 'repair' in w.lower() or 'unreadable' in w.lower()]
        write_json(_path(root), d)


def record_step_failure(step, command='', root=ROOT):
    with locked(root):
        d = _load(root)
        d.setdefault('steps_failed', []).append({'step': step, 'command': command})
        write_json(_path(root), d)


def record_warning(message, root=ROOT):
    with locked(root):
        d = _load(root)
        d['warnings'] = _unique(list(d.get('warnings') or []) + [message])
        d['manual_warnings'] = _unique(list(d.get('manual_warnings') or []) + [message])
        write_json(_path(root), d)


def record_refresh(day, out, root=ROOT, full=None, crash=None):
    root = Path(root)
    errors, warnings = refresh_issues(day, out, root)
    if crash:
        errors.append(f'Refresh stopped: {crash}')
    if full is None:
        full = os.environ.get('QISO_FULL_DAILY_RUN') == '1'
    with locked(root):
        old = _load(root)
        now = now_utc()
        if full and old.get('day') == day and old.get('source') == 'run_daily':
            old['refresh_errors'] = errors
            old['refresh_warnings'] = warnings
            old['errors'] = _unique(list(old.get('errors') or []) + errors)
            old['warnings'] = _unique(list(old.get('warnings') or []) + warnings)
            write_json(_path(root), old)
            return old['status']

        # Periodic and manual refreshes must not hide warnings from, or reset the clock of,
        # the morning's full daily run.
        if old.get('source') == 'run_daily' and old.get('status') != 'running':
            base_errors = list(old.get('daily_errors', old.get('errors') or []))
            base_warnings = list(old.get('daily_warnings', old.get('warnings') or []))
            old['daily_errors'] = base_errors
            old['daily_warnings'] = base_warnings
            old['errors'] = _unique(base_errors + errors)
            if any('odds history file' in w.lower() for w in base_warnings):
                warnings = [w for w in warnings if 'odds history file' not in w.lower()]
            old['warnings'] = _unique(base_warnings + warnings)
            old['status'] = 'failed' if old['errors'] else ('warning' if old['warnings'] else 'ok')
            old['success'] = not old['errors']
            old['last_refresh'] = {
                'at_utc': now, 'at_pt': pt_label(now), 'errors': errors, 'warnings': warnings,
            }
            write_json(_path(root), old)
            return old['status']

        d = {
            'version': 1, 'day': day, 'source': 'refresh_nb38',
            'started_at_utc': now, 'errors': errors, 'warnings': warnings,
            'last_success_at_utc': old.get('last_success_at_utc'),
        }
        _finish(d, now)
        write_json(_path(root), d)
        return d['status']


CRITICAL_COMMANDS = ('export_picks.py', 'live_board.py', 'refresh_nb38.py', 'qiso.record_rebuild', 'prospective_recorder.py')


def finish_daily(day, root=ROOT, exit_code=0):
    root = Path(root)
    with locked(root):
        d = _load(root)
        if d.get('day') != day or d.get('source') != 'run_daily':
            d = {'version': 1, 'day': day, 'source': 'run_daily', 'started_at_utc': now_utc(),
                 'last_success_at_utc': d.get('last_success_at_utc')}
        errors = list(d.get('refresh_errors') or [])
        warnings = list(d.get('refresh_warnings') or []) + list(d.get('manual_warnings') or [])
        warnings += list(d.get('earlier_warnings') or []) + audit_warnings(day, root)
        failed = d.get('steps_failed') or []
        forecasts = [f for f in failed if 'daily_qiso.py' in f.get('command', '')]
        for f in failed:
            cmd = f.get('command') or ''
            name = f.get('step') or 'unknown'
            parts = cmd.split()
            script = next((p for p in parts if p.endswith('.py') or p in ('qiso.record_rebuild',)), '')
            label = script or name
            if script == 'refresh_qiso.py' and '--sport' in parts:
                i = parts.index('--sport')
                if i + 1 < len(parts):
                    label = f'ESPN {parts[i+1].upper()} refresh'
            if script == 'daily_qiso.py':
                continue
            if script in CRITICAL_COMMANDS:
                errors.append(f'{label} failed')
            else:
                warnings.append(f'{label} failed')
        if len(forecasts) >= 2:
            errors.append('Daily forecast failed')
        elif len(forecasts) == 1:
            if '--online-fixtures' in forecasts[0].get('command', ''):
                warnings.append('Online forecast failed; cached fixtures were used')
            else:
                errors.append('Daily forecast failed')
        if not (root / 'reports/daily/picks' / f'picks-{day}.csv').is_file():
            errors.append(f'No picks file for {day}')
        if exit_code and not errors and not warnings:
            errors.append(f'Daily run exited with status {exit_code}')
        d['errors'] = _unique(errors)
        d['warnings'] = _unique(warnings)
        d['daily_errors'] = list(d['errors'])
        d['daily_warnings'] = list(d['warnings'])
        _finish(d)
        write_json(_path(root), d)
        return d


def evaluate(root=ROOT, now=None):
    now = now or datetime.now(timezone.utc)
    d = _load(root)
    if not d:
        return {'level': 'warning', 'text': 'Daily run status unavailable · no status recorded', 'details': []}
    status = d.get('status')
    errors = list(d.get('errors') or [])
    warnings = list(d.get('warnings') or [])
    last = d.get('last_success_at_utc')
    stale = False
    last_dt = None
    if last:
        try:
            last_dt = datetime.fromisoformat(str(last).replace('Z', '+00:00'))
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
        except ValueError:
            last_dt = None
    if last_dt is not None:
        stale = now - last_dt > timedelta(hours=STALE_HOURS)

    if status == 'failed':
        reason = errors[0] if errors else 'unknown error'
        if len(errors) > 1:
            reason += f' (+{len(errors)-1} more)'
        return {'level': 'failed', 'text': f'Daily run FAILED · {reason}', 'details': errors + warnings}
    if stale:
        reason = f'last successful run {pt_label(last)}'
        return {'level': 'failed', 'text': f'Daily run FAILED · {reason} (over 26 hours ago)', 'details': warnings}
    if status == 'running':
        started = d.get('started_at_utc')
        try:
            age = now - datetime.fromisoformat(started)
        except (TypeError, ValueError):
            age = timedelta(days=2)
        if age > timedelta(hours=1):
            return {'level': 'failed', 'text': 'Daily run FAILED · run did not finish', 'details': warnings}
        return {'level': 'warning', 'text': f'Daily run in progress · started {pt_label(started)}', 'details': warnings}
    if not last_dt:
        return {'level': 'failed', 'text': 'Daily run FAILED · no successful run recorded', 'details': warnings}
    t = pt_label(d.get('finished_at_utc') or last)
    if status == 'warning':
        return {'level': 'warning', 'text': f'Daily run warnings · {t} · {len(warnings)} warning' + ('' if len(warnings) == 1 else 's'),
                'details': warnings}
    return {'level': 'ok', 'text': f'Daily run OK · {t}', 'details': []}


def badge_html(root=ROOT, now=None):
    state = evaluate(root, now)
    e = lambda x: html.escape(str(x), quote=True)
    details = ''.join(f'<li>{e(x)}</li>' for x in state['details'])
    label = f'<span class="qrs-dot" aria-hidden="true"></span><span>{e(state["text"])}</span>'
    if details:
        inner = f'<details><summary>{label}</summary><ul>{details}</ul></details>'
    else:
        inner = f'<div class="qrs-label">{label}</div>'
    d = _load(root)
    last = e(d.get('last_success_at_utc') or '')
    return f"""<style id="qiso-run-status-css">
#qiso-run-status{{position:fixed;right:8px;bottom:calc(8px + env(safe-area-inset-bottom));z-index:9000;max-width:min(420px,calc(100vw - 16px));box-sizing:border-box;
border:1px solid;border-radius:12px;background:#101214;font:600 12px/1.3 system-ui,-apple-system,sans-serif;box-shadow:0 3px 12px rgba(0,0,0,.5);overflow-wrap:anywhere}}
#qiso-run-status.ok{{color:#86efac;border-color:#22c55e}}
#qiso-run-status.warning{{color:#fcd34d;border-color:#f59e0b}}
#qiso-run-status.failed{{color:#fca5a5;border-color:#ef4444}}
#qiso-run-status summary,#qiso-run-status .qrs-label{{display:flex;align-items:center;gap:6px;padding:7px 10px}}
#qiso-run-status summary{{min-height:36px;cursor:pointer;list-style:none}}
#qiso-run-status summary::-webkit-details-marker{{display:none}}
#qiso-run-status summary:after{{content:'+';margin-left:2px;color:inherit}}
#qiso-run-status details[open] summary:after{{content:'−'}}
#qiso-run-status .qrs-dot{{width:8px;height:8px;border-radius:50%;background:currentColor;flex:0 0 auto}}
#qiso-run-status ul{{margin:0;padding:0 12px 10px 26px;max-height:40vh;overflow:auto;font-weight:400;color:#e5e7eb}}
#qiso-run-status li{{margin-top:4px}}
</style><aside id="qiso-run-status" class="{e(state['level'])}" role="status" aria-label="Daily run status" data-last-success="{last}">{inner}</aside>
<script>(function(){{var b=document.getElementById('qiso-run-status');if(!b)return;
function check(){{var t=Date.parse(b.getAttribute('data-last-success')||'');if(!isNaN(t)&&Date.now()-t>26*3600000&&!b.classList.contains('failed')){{location.reload();}}}}
setInterval(check,60000);}})();</script>"""


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action', choices=['start', 'fail', 'warn', 'finish', 'show'])
    ap.add_argument('value', nargs='?', default='')
    ap.add_argument('--command', default='')
    ap.add_argument('--exit-code', type=int, default=0)
    a = ap.parse_args()
    day = a.value or datetime.now(PT).date().isoformat()
    if a.action == 'start':
        start_daily(day)
    elif a.action == 'fail':
        record_step_failure(a.value, a.command)
    elif a.action == 'warn':
        record_warning(a.value)
    elif a.action == 'finish':
        d = finish_daily(day, exit_code=a.exit_code)
        print(f"Daily run status: {d['status']} ({len(d['errors'])} errors, {len(d['warnings'])} warnings)")
    else:
        print(json.dumps(evaluate(), indent=2, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

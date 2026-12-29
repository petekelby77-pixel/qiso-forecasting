"""Daily changelog and edge-move alerts. Display and tracking only."""
from __future__ import annotations

import contextlib
import csv
import fcntl
import hashlib
import io
import json
import os
import re
import subprocess
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from qiso import phase1_rules as p1

ROOT = Path(__file__).resolve().parents[1]
PT = ZoneInfo('America/Los_Angeles')
KEEP_DAYS = 14
LINE_MOVE = 1.5
EDGE_MOVE = 2.0
CATEGORIES = {
    'added': 'Added',
    'dropped': 'Dropped',
    'flipped': 'Side flipped',
    'gate_gained': 'Now passes edge filter',
    'gate_lost': 'No longer passes edge filter',
    'line_moves': 'Line moves (1.5+ pts)',
    'flagged': 'Newly flagged or benched',
}


def now_utc():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def pt_label(value, with_date=True):
    try:
        d = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        d = d.astimezone(PT)
        return d.strftime('%b %-d, %-I:%M %p PT' if with_date else '%-I:%M %p PT')
    except (TypeError, ValueError):
        return ''


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {} if default is None else default


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.' + path.name, suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=1, ensure_ascii=False, default=str)
            f.write('\n')
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except Exception:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


@contextlib.contextmanager
def locked(root):
    name = hashlib.sha1(str(Path(root).resolve()).encode()).hexdigest()[:16]
    path = Path(tempfile.gettempdir()) / f'qiso-daily-changes-{name}.lock'
    with open(path, 'a') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def valid_day(day):
    d = date.fromisoformat(str(day))
    return d.isoformat()


def key(r):
    sp, eid = p1._row_key(r)
    if not eid:
        eid = f"{p1._s(r.get('away'))} @ {p1._s(r.get('home'))}|{p1._s(r.get('start_pt'))}"
    return f'{sp}:{eid}'


def truth(v):
    return p1._s(v).strip().lower() in ('true', '1', '1.0')


def picks_days(root=ROOT, picks_dir=None):
    d = Path(picks_dir) if picks_dir else Path(root) / 'reports/daily/picks'
    out = []
    for p in d.glob('picks-*.csv'):
        m = re.fullmatch(r'picks-(\d{4}-\d{2}-\d{2})\.csv', p.name)
        if m:
            out.append(m.group(1))
    return sorted(out)


def edge(r):
    """Current injury-adjusted win probability minus the matching no-vig market probability."""
    from qiso.market_disagree import market_for_pick
    prob = p1._f(r.get('pick_prob'))
    market = market_for_pick(r)
    if prob is None or market is None:
        return None, prob, market
    return round((prob - market) * 100.0, 2), prob, market


def fmt_line(v, signed=False):
    if v is None:
        return '—'
    if signed:
        return 'PK' if abs(v) < 1e-9 else f'{v:+g}'
    return f'{v:g}'


def total_side(v):
    s = p1._s(v).strip().lower()
    if s.startswith('over'):
        return 'Over'
    if s.startswith('under'):
        return 'Under'
    return ''


def current_record(root=ROOT):
    d = read_json(Path(root) / 'data/record_ledger.json')
    if not isinstance(d, dict) or not isinstance(d.get('overall'), dict):
        return None
    o = d['overall']
    w, l = p1._f(o.get('w')), p1._f(o.get('l'))
    if w is None or l is None:
        return None
    return {'w': int(w), 'l': int(l), 'pct': round(100.0 * w / (w + l), 1) if w + l else None,
            'last': p1._s(d.get('last')), 'generated_at_utc': p1._s(d.get('generated_at_utc'))}


def snapshot(day, root=ROOT, rows=None, v2=None, segs=None):
    root = Path(root)
    picks = root / 'reports/daily/picks'
    if rows is None:
        _, rows = p1._read_csv(picks / f'picks-{day}.csv')
    if v2 is None:
        v2 = p1.load_v2_map(day, picks)
    from qiso.market_disagree import warning
    out = {}
    # Older boards predate saved benching flags. Recover those flags from the record at that time
    # only if possible; otherwise use the snapshot's saved flags.
    legacy = None
    for r in rows:
        k = key(r)
        if k in out:
            continue
        sp = p1._sport_key(r.get('sport'))
        v = v2.get(p1._row_key(r), {})
        flags = {}
        md, reason = warning(r)
        if md:
            flags['market_disagree'] = 'Market disagrees' + (f' ({reason})' if reason else '')
        if truth(r.get('dk_kalshi_split_flagged')):
            flags['dk_kalshi'] = 'DraftKings and Kalshi disagree'
        if 'benched_segment' in r and p1._s(r.get('benched_segment')) != '':
            benched = truth(r.get('benched_segment'))
            blabel = p1._s(r.get('benched_reason'))
        elif segs is not None:
            benched, info = p1.is_benched(sp, 'winner', segs)
            blabel = info['label'] if info else ''
        else:
            if legacy is None:
                legacy = legacy_segments(root, day)
            benched, info = p1.is_benched(sp, 'winner', legacy)
            blabel = info['label'] if info else ''
        if benched:
            flags['benched'] = 'Benched' + (f': {blabel}' if blabel else '')
        if truth(r.get('benched_total_segment')) and total_side(r.get('over_under_pick')):
            flags['benched_total'] = 'Benched total'
        ep, _, _ = edge(r)
        passed = ep is not None and ep >= p1.MIN_EDGE_PTS - 1e-9 and not md and not benched
        pick = p1._s(r.get('pick'))
        out[k] = {
            'sport': p1._league_key(sp),
            'event_id': p1._row_key(r)[1],
            'game': f"{p1._s(r.get('away'))} @ {p1._s(r.get('home'))}",
            'start_pt': p1._s(r.get('start_pt')),
            'pick': pick,
            'headline': p1._s(v.get('v2_pick')) or pick,
            'total': total_side(r.get('over_under_pick')),
            'edge': ep,
            'edge_pass': bool(passed),
            'home_spread': p1._f(r.get('market_home_spread')),
            'market_total': p1._f(r.get('market_total')),
            'flags': flags,
        }
    return out


def legacy_segments(root, day):
    """Benching as of an older board that did not save benching flags."""
    d = historical_record_doc(root, day)
    if not d:
        return {}
    counts = {}
    for r in d.get('records', []):
        res = p1._s(r.get('result')).lower()
        if res in ('win', 'loss'):
            c = counts.setdefault(p1._sport_key(r.get('sport')), [0, 0])
            c[0 if res == 'win' else 1] += 1
    out = {}
    for sp, (w, l) in counts.items():
        n = w + l
        pct = round(100.0 * w / n, 1)
        if n >= p1.BENCH_MIN_PICKS and pct < p1.BENCH_MIN_PCT:
            out[(sp, 'winner')] = {'label': f'{sp} ML ({w}–{l}, {pct:.1f}%)'}
    return out


def _git(root, *args):
    try:
        r = subprocess.run(['git', '-C', str(root), *args], capture_output=True, text=True, timeout=10)
        return r.stdout if r.returncode == 0 else ''
    except (OSError, subprocess.SubprocessError):
        return ''


def historical_record_doc(root, day):
    """Record saved during or before a given Pacific day, from local Git history if available."""
    root = Path(root)
    nxt = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    revs = _git(root, 'log', '--format=%H %cI', '-30', '--', 'data/record_ledger.json').splitlines()
    for line in revs:
        try:
            rev, ts = line.split(' ', 1)
            dt = datetime.fromisoformat(ts).astimezone(PT).date().isoformat()
            if dt < nxt:
                d = json.loads(_git(root, 'show', f'{rev}:data/record_ledger.json'))
                if isinstance(d, dict):
                    return d
        except (ValueError, TypeError):
            continue
    return None


def previous_record(root, prev_day):
    d = historical_record_doc(root, prev_day)
    source = 'previous refresh'
    if not d:
        # The official records carry their game date; reconstruct the settled record before this day.
        cur = read_json(Path(root) / 'data/record_ledger.json')
        if not isinstance(cur, dict) or not isinstance(cur.get('records'), list):
            return None
        d0 = None
        w = l = 0
        dates = []
        limit = (date.fromisoformat(prev_day) + timedelta(days=1)).isoformat()
        # A refresh settles games from the preceding days. Exclude games dated on the previous refresh day
        # and later, since those would normally be settled by the next refresh.
        for r in cur['records']:
            rd = p1._s(r.get('date'))
            if rd and rd < prev_day:
                if r.get('result') == 'win':
                    w += 1
                elif r.get('result') == 'loss':
                    l += 1
                else:
                    continue
                dates.append(rd)
        if not (w + l):
            return None
        return {'w': w, 'l': l, 'pct': round(100.0 * w / (w + l), 1), 'last': max(dates),
                'generated_at_utc': '', 'source': 'reconstructed from official ledger'}
    o = d.get('overall') or {}
    w, l = int(o.get('w') or 0), int(o.get('l') or 0)
    return {'w': w, 'l': l, 'pct': round(100.0 * w / (w + l), 1) if w + l else None,
            'last': p1._s(d.get('last')), 'generated_at_utc': p1._s(d.get('generated_at_utc')), 'source': source}


def compare(day, prev, cur):
    changes = {k: [] for k in CATEGORIES}

    def add(cat, s, text, **extra):
        item = {'game': s['game'], 'sport': s['sport'], 'event_id': s['event_id'], 'text': text}
        item.update(extra)
        changes[cat].append(item)

    for k, c in cur.items():
        if k not in prev:
            add('added', c, c['headline'] or c['pick'])
    for k, p in prev.items():
        if k not in cur:
            past = bool(p.get('start_pt')) and p['start_pt'][:10] < day
            add('dropped', p, (p['headline'] or p['pick']) + (' · earlier game' if past else ''), earlier=past)
    for k, c in cur.items():
        p = prev.get(k)
        if p is None:
            continue
        flips = []
        if p['pick'] and c['pick'] and p['pick'] != c['pick']:
            flips.append(f"QISO: {p['pick']} → {c['pick']}")
        if p['headline'] and c['headline'] and p['headline'] != c['headline']:
            if not (p['headline'] == p['pick'] and c['headline'] == c['pick']):
                flips.append(f"Headline: {p['headline']} → {c['headline']}")
        if p.get('total') and c.get('total') and p['total'] != c['total']:
            flips.append(f"Total: {p['total']} → {c['total']}")
        if flips:
            add('flipped', c, '; '.join(flips))
        if p['edge_pass'] != c['edge_pass']:
            def ed(x):
                return 'n/a' if x is None else f'{x:+.1f}'
            add('gate_gained' if c['edge_pass'] else 'gate_lost', c,
                f"{c['pick']} · edge {ed(p['edge'])} → {ed(c['edge'])}")
        lines = []
        for field, label, signed in (('home_spread', 'Home spread', True), ('market_total', 'Total', False)):
            a, b = p.get(field), c.get(field)
            if a is not None and b is not None and abs(b - a) >= LINE_MOVE - 1e-9:
                lines.append(f'{label} {fmt_line(a, signed)} → {fmt_line(b, signed)} ({b-a:+g})')
        if lines:
            add('line_moves', c, '; '.join(lines))
        new = [v for f, v in c['flags'].items() if f not in p.get('flags', {})]
        if new:
            add('flagged', c, '; '.join(new))
    return changes


def changelog_path(day, root=ROOT):
    return Path(root) / 'data/changelog' / f'{valid_day(day)}.json'


def generate(day, root=ROOT, baseline=None):
    """Write the day's changelog against the previous refresh. Repeated runs reuse the same baseline."""
    root = Path(root)
    day = valid_day(day)
    picks = root / 'reports/daily/picks'
    if not (picks / f'picks-{day}.csv').is_file():
        return {'ok': False, 'reason': f'no picks file for {day}'}
    with locked(root):
        path = changelog_path(day, root)
        existing = read_json(path)
        if not isinstance(existing, dict):
            existing = {}
        base = existing.get('baseline') or baseline
        if not base:
            earlier = [d for d in picks_days(root) if d < day]
            cdir = root / 'data/changelog'
            if cdir.is_dir():
                earlier += [p.stem for p in cdir.glob('*.json')
                            if re.fullmatch(r'\d{4}-\d{2}-\d{2}', p.stem) and p.stem < day]
            prev_day = max(earlier) if earlier else None
            if prev_day:
                saved = read_json(changelog_path(prev_day, root))
                if isinstance(saved, dict) and isinstance(saved.get('snapshot'), dict):
                    base = {'day': prev_day, 'picks': saved['snapshot'], 'record': saved.get('current_record')}
                else:
                    base = {'day': prev_day, 'picks': snapshot(prev_day, root),
                            'record': previous_record(root, prev_day)}
            else:
                base = {'day': None, 'picks': {}, 'record': None}

        cur = snapshot(day, root)
        rec = current_record(root)
        changes = compare(day, base.get('picks') or {}, cur)
        before = base.get('record')
        record = {'previous': before, 'current': rec}
        if before and rec:
            record.update({'wins': rec['w'] - before['w'], 'losses': rec['l'] - before['l'],
                           'pct': round(rec['pct'] - before['pct'], 1)
                           if rec.get('pct') is not None and before.get('pct') is not None else None})
        doc = {
            'version': 1, 'day': day, 'previous_day': base.get('day'),
            'counts': {k: len(v) for k, v in changes.items()},
            'changes': changes, 'record': record,
            'current_record': rec, 'baseline': base, 'snapshot': cur,
        }
        compare_old = {k: v for k, v in existing.items() if k != 'generated_at_utc'}
        changed = compare_old != doc
        if changed:
            doc['generated_at_utc'] = now_utc()
            write_json(path, doc)

        cutoff = (date.fromisoformat(day) - timedelta(days=KEEP_DAYS - 1)).isoformat()
        for p in (root / 'data/changelog').glob('*.json'):
            if re.fullmatch(r'\d{4}-\d{2}-\d{2}', p.stem) and p.stem < cutoff:
                p.unlink()
        return {'ok': True, 'file': str(path.relative_to(root)), 'changed': changed,
                'previous_day': doc['previous_day'], 'counts': doc['counts']}


def alert_label(delta):
    return f"Edge {'▲' if delta > 0 else '▼'}{abs(delta):.1f}"


def _started(r, now=None):
    state = p1._s(r.get('game_state')).strip().lower()
    if state in ('in', 'post', 'final', 'finished', 'completed', 'canceled', 'cancelled'):
        return True
    s = p1._s(r.get('start_pt')).strip()
    if len(s) >= 16:
        try:
            st = datetime.strptime(s[:16], '%Y-%m-%d %H:%M').replace(tzinfo=PT)
            return (now or datetime.now(PT)) >= st
        except ValueError:
            pass
    return False


def _side_values(r):
    """Current probability, market probability and edge for a row."""
    return edge(r)


def _current_for_posted(r, posted_side):
    """Compare the same side that was posted, even if the current pick flipped."""
    pick = p1._s(r.get('pick'))
    if pick == posted_side:
        return edge(r)
    tmp = dict(r)
    home, away = p1._s(r.get('home')), p1._s(r.get('away'))
    if posted_side == home:
        prob = p1._f(r.get('p_home'))
    elif posted_side == away:
        prob = p1._f(r.get('p_away'))
        if prob is None and p1._sport_key(r.get('sport')) != 'SOCCER':
            h = p1._f(r.get('p_home'))
            prob = 1.0 - h if h is not None else None
    else:
        prob = None
    from qiso.adjusted_edges import implied
    _, _, m = edge(r)
    market = None
    sp = p1._sport_key(r.get('sport'))
    if m is not None and sp != 'SOCCER' and {pick, posted_side} == {home, away}:
        market = 1.0 - m
    elif sp == 'SOCCER':
        h, a = implied(r.get('market_ml_home')), implied(r.get('market_ml_away'))
        # Without the draw price, two-way odds cannot give a no-vig soccer probability.
        del h, a
    if prob is None or market is None:
        return None, prob, market
    return round((prob - market) * 100.0, 2), prob, market


def first_committed_rows(day, root=ROOT):
    """First committed picks for a day, used only when initializing this feature mid-day."""
    root = Path(root)
    rel = f'reports/daily/picks/picks-{day}.csv'
    lines = _git(root, 'log', '--diff-filter=A', '--format=%H %cI', '--', rel).splitlines()
    if not lines:
        return {}, None
    rev, ts = lines[-1].split(' ', 1)
    text = _git(root, 'show', f'{rev}:{rel}')
    if not text:
        return {}, None
    return {key(r): r for r in csv.DictReader(io.StringIO(text))}, {'commit': rev[:7], 'time': ts}


def _load_posted(root):
    path = Path(root) / 'data/posted_edges.json'
    if not path.is_file():
        return {'version': 1, 'days': {}}
    # Do not overwrite an unreadable file: it holds the original posted values.
    d = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(d, dict) or not isinstance(d.setdefault('days', {}), dict):
        raise ValueError('data/posted_edges.json has an unexpected format')
    return d


def update_edges(day, root=ROOT, write=True, bootstrap=False, source='refresh'):
    root = Path(root)
    day = valid_day(day)
    picks = root / 'reports/daily/picks' / f'picks-{day}.csv'
    _, rows = p1._read_csv(picks)
    path = root / 'data/posted_edges.json'
    with locked(root):
        store = _load_posted(root)
        before = json.dumps(store, sort_keys=True)
        days = store['days']
        initial = {}
        first = None
        if bootstrap and day not in days and write:
            initial, first = first_committed_rows(day, root)
        saved = days.setdefault(day, {}) if rows else days.get(day, {})
        now = now_utc()
        for r in rows:
            k = key(r)
            game = f"{p1._s(r.get('away'))} @ {p1._s(r.get('home'))}"
            entry = saved.get(k)
            if entry is None or entry.get('posted_edge') is None:
                origin = r
                meta = {'posted_at_utc': now, 'source': source}
                ir = initial.get(k)
                if ir is not None and edge(ir)[0] is not None:
                    origin = ir
                    meta = {'posted_at_utc': first['time'], 'source': 'first committed picks',
                            'commit': first['commit']}
                value, prob, market = edge(origin)
                if entry is None or value is not None:
                    entry = {
                        'sport': p1._league_key(r.get('sport')), 'event_id': p1._row_key(r)[1],
                        'game': game, 'start_pt': p1._s(r.get('start_pt')),
                        'pick': p1._s(origin.get('pick')),
                        'posted_edge': value,
                        'posted_pick_prob': prob, 'posted_market_prob': market,
                        **meta,
                    }
                    saved[k] = entry
            if entry.get('posted_edge') is None:
                continue
            if _started(r) and 'current_edge' in entry:
                continue
            if _started(r) and entry.get('source') == source and entry.get('posted_at_utc') == now:
                pass
            value, prob, market = _current_for_posted(r, entry.get('pick'))
            if value is None:
                continue
            if _started(r):
                # Don't create fresh alerts for games that already started.
                entry.setdefault('current_edge', entry['posted_edge'])
                continue
            delta = round(value - float(entry['posted_edge']), 2)
            entry['current_edge'] = value
            entry['current_pick_prob'] = prob
            entry['current_market_prob'] = market
            entry['current_pick'] = p1._s(r.get('pick'))
            if abs(delta) > EDGE_MOVE + 1e-9:
                old = entry.get('alert') or {}
                alert = {
                    'key': k, 'sport': entry['sport'], 'game': game,
                    'pick': entry['pick'], 'current_pick': p1._s(r.get('pick')),
                    'posted_edge': entry['posted_edge'], 'current_edge': value,
                    'delta': delta, 'label': alert_label(delta),
                    'first_alert_utc': old.get('first_alert_utc') or now,
                }
                alert['updated_at_utc'] = old.get('updated_at_utc') if old.get('delta') == delta else now
                entry['alert'] = alert
            elif entry.get('alert'):
                gone = dict(entry['alert'])
                gone['cleared_at_utc'] = now
                entry.setdefault('cleared_alerts', []).append(gone)
                entry['alert'] = None
        cutoff = (date.fromisoformat(day) - timedelta(days=KEEP_DAYS - 1)).isoformat()
        for d in list(days):
            if d < cutoff:
                del days[d]
        changed = before != json.dumps(store, sort_keys=True)
        if write and changed:
            write_json(path, store)
    alerts = active_alerts(day, root, store=store)
    return {'day': day, 'changed': bool(write and changed), 'tracked': len(store['days'].get(day, {})),
            'alerts': alerts}


def active_alerts(day, root=ROOT, store=None):
    if store is None:
        store = read_json(Path(root) / 'data/posted_edges.json')
    try:
        entries = (store.get('days') or {}).get(day) or {}
        alerts = [e['alert'] for e in entries.values() if isinstance(e, dict) and e.get('alert')]
    except AttributeError:
        return []
    return sorted(alerts, key=lambda a: (-abs(float(a.get('delta') or 0)), a.get('game') or ''))


def alert_text(a):
    flip = ''
    if a.get('current_pick') and a['current_pick'] != a.get('pick'):
        flip = f"; current pick {a['current_pick']}"
    return (f"{a['label']} · {a.get('sport', '')} {a.get('game', '')} · {a.get('pick', '')}: "
            f"{a['posted_edge']:+.1f} → {a['current_edge']:+.1f} pts{flip}")

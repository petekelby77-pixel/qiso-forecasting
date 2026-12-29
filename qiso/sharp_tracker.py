"""Persistent, display-only tracking of sharp betting-split and reverse-line-movement signals.

Research and tracking only, not betting advice. Never changes QISO picks.
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import csv
import fcntl
import hashlib
import io
import json
import math
import os
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from qiso import sharp_splits as ss
from qiso import sharp_totals as st

ROOT = Path(__file__).resolve().parents[1]
PT = ZoneInfo('America/Los_Angeles')
LOG_FILE = 'data/sharp_signals_log.json'
GAP_THRESHOLD = ss.SHARP_GAP_PTS
RLM_SPREAD = 0.5
RLM_TOTAL = 1.0
MAX_AGE = st.MAX_AGE
BREAK_EVEN = 52.4
LIVE_URL = 'https://qiso-forecasting.onrender.com/api/sharp-signals'
FINAL = ('win', 'loss', 'push')
ALIASES = {
    'liu': 'long island university',
    'university at albany': 'ualbany',
    'fdu': 'fairleigh dickinson',
    'penn': 'pennsylvania',
    'southeastern louisiana': 'se louisiana',
    'miami fl': 'miami',
    'miami florida': 'miami',
}


def now_utc():
    return datetime.now(timezone.utc)


def num(v):
    try:
        if v is None or isinstance(v, bool) or v == '':
            return None
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def ts(v):
    if isinstance(v, datetime):
        return v.astimezone(timezone.utc) if v.tzinfo else v.replace(tzinfo=timezone.utc)
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).strip().replace('Z', '+00:00'))
        return d.astimezone(timezone.utc) if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def iso(d):
    return d.astimezone(timezone.utc).isoformat() if d else None


def pt_day(d):
    return d.astimezone(PT).date().isoformat()


def sport(v):
    return st.sport_name(v)


def eid(v):
    s = str(v or '').strip()
    return s[:-2] if s.endswith('.0') and s[:-2].isdigit() else s


def truth(v):
    return str(v).strip().lower() in ('true', '1', '1.0')


def implied(odds):
    x = num(odds)
    if x is None or x == 0:
        return None
    return 100.0 / (x + 100.0) if x > 0 else -x / (-x + 100.0)


def novig(h, a):
    x, y = implied(h), implied(a)
    if x is None or y is None or x + y <= 0:
        return None
    return round(x / (x + y), 6)


def empty():
    return {
        'schema': 1,
        'rules': {'money_ticket_gap': GAP_THRESHOLD, 'rlm_spread_points': RLM_SPREAD,
                  'rlm_total_points': RLM_TOTAL},
        'updated_utc': None,
        'signals': {},
    }


def read_log(root=ROOT):
    p = Path(root) / LOG_FILE
    if not p.exists():
        return empty()
    d = json.loads(p.read_text(encoding='utf-8'))
    if not isinstance(d, dict) or not isinstance(d.get('signals'), dict):
        raise ValueError(f'{LOG_FILE} has an unexpected format')
    return d


@contextlib.contextmanager
def locked(root):
    name = hashlib.sha1(str(Path(root).resolve()).encode()).hexdigest()[:16]
    p = Path(tempfile.gettempdir()) / f'qiso-sharp-tracker-{name}.lock'
    with p.open('a') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def save(root, data):
    p = Path(root) / LOG_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.sharp-signals-', suffix='.tmp', dir=str(p.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=1, ensure_ascii=False)
            f.write('\n')
        os.chmod(tmp, 0o644)
        os.replace(tmp, p)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)


def parse(name, text):
    if text is None or text == '':
        return [] if name.endswith('.csv') else {}
    if name.endswith('.csv'):
        return list(csv.DictReader(io.StringIO(text.lstrip('\ufeff'))))
    try:
        return json.loads(text)
    except ValueError:
        return {}


class Data:
    """Read-only view of current files, or of the files saved in one historical commit."""

    def __init__(self, root=ROOT, commit=None):
        self.root = Path(root)
        self.commit = commit
        self.cache = {}
        self.tree = None
        if commit:
            out = git(self.root, 'ls-tree', '-r', '--name-only', commit, '--', 'data', 'reports/daily/picks')
            self.tree = set((out or '').splitlines())

    def get(self, name):
        if name not in self.cache:
            text = None
            if self.commit:
                if name in self.tree:
                    text = git(self.root, 'show', f'{self.commit}:{name}')
            else:
                try:
                    text = (self.root / name).read_text(encoding='utf-8-sig')
                except OSError:
                    pass
            self.cache[name] = parse(name, text)
        return self.cache[name]

    def obj(self, name):
        v = self.get(name)
        return v if isinstance(v, dict) else {}

    def rows(self, name):
        v = self.get(name)
        return v if isinstance(v, list) else []

    def picks(self, day):
        key = ('_picks', day)
        if key not in self.cache:
            out = {}
            d = datetime.fromisoformat(day).date()
            # The previous day's file can contain next-day fixtures. Prefer the current file.
            for offset in (-2, -1, 0):
                dd = (d + timedelta(days=offset)).isoformat()
                for r in self.rows(f'reports/daily/picks/picks-{dd}.csv'):
                    k = f"{sport(r.get('sport'))}:{eid(r.get('event_id'))}"
                    out[k] = r
            self.cache[key] = out
        return self.cache[key]

    def candidates(self, day):
        key = ('_candidates', day)
        if key in self.cache:
            return self.cache[key]
        out = {}

        def add(sp, event, away, home, start):
            sp, event, start = sport(sp), eid(event), ts(start)
            if event and away and home and start and pt_day(start) == day:
                k = f'{sp}:{event}'
                out[k] = {'key': k, 'sport': sp, 'event_id': event, 'away': away, 'home': home,
                          'start_utc': iso(start)}

        for k, o in (self.obj('data/opening_line_snapshots.json').get('games') or {}).items():
            add(o.get('sport'), o.get('event_id'), o.get('away_name'), o.get('home_name'), o.get('start_utc'))
        for c in (self.obj('data/clv_line_log.json').get('picks') or {}).values():
            add(c.get('sport'), c.get('event_id'), c.get('away'), c.get('home'), st.local_start(c.get('start_pt')))
        for g in self.obj('data/live/live_status.json').get('games') or []:
            add(g.get('sport'), g.get('event_id'), g.get('away_name'), g.get('home_name'), g.get('start_utc'))
        for r in self.picks(day).values():
            add(r.get('sport'), r.get('event_id'), r.get('away'), r.get('home'), st.local_start(r.get('start_pt')))
        # Older games may only remain in the ESPN history cache.
        for sp in ss.LEAGUE_PATHS:
            for r in self.espn(sp).get(day, []):
                k = f"{sp}:{eid(r.get('event_id'))}"
                if k not in out:
                    add(sp, r.get('event_id'), r.get('away_name'), r.get('home_name'), r.get('start_utc'))
        self.cache[key] = list(out.values())
        return self.cache[key]

    def espn(self, sp, extra=False):
        key = ('_espn', sp, extra)
        if key not in self.cache:
            groups = {}
            for folder in (('espn_cache', 'espn_recent') if extra else ('espn_cache',)):
                for r in self.rows(f'data/{folder}/{sp}.csv'):
                    t = ts(r.get('start_utc'))
                    d = pt_day(t) if t else r.get('date')
                    groups.setdefault(d, []).append(r)
            self.cache[key] = groups
        return self.cache[key]

    def lines(self):
        """Canonical pregame quotes: home spread, total, or home moneyline probability/odds."""
        if '_lines' in self.cache:
            return self.cache['_lines']
        out = {}

        def add(k, market, when, value, source, start=None, **extra):
            t, s = ts(when), ts(start)
            if t is None or value is None:
                return
            if s is not None and t >= s:
                return
            q = {'time': t, 'value': value, 'source': source}
            q.update({a: b for a, b in extra.items() if b is not None})
            out.setdefault((k, market), []).append(q)

        def bundle(k, when, spread, total, mh, ma, source, start=None, hp=None):
            add(k, 'spread', when, num(spread), source, start)
            add(k, 'total', when, num(total), source, start)
            mh, ma = num(mh), num(ma)
            p = hp if hp is not None else novig(mh, ma)
            if p is not None or mh is not None or ma is not None:
                add(k, 'moneyline', when, p if p is not None else 'odds', source, start,
                    home_odds=mh, away_odds=ma, home_prob=p)

        for k0, o in (self.obj('data/opening_line_snapshots.json').get('games') or {}).items():
            k = f"{sport(o.get('sport'))}:{eid(o.get('event_id'))}"
            start = o.get('start_utc')
            bundle(k, o.get('first_seen_utc'), o.get('opener_market_spread'), o.get('opener_market_total'),
                   o.get('opener_ml_home'), o.get('opener_ml_away'), 'opening_line_snapshots', start)
            for s in o.get('snapshots') or []:
                bundle(k, s.get('observed_utc'), s.get('market_spread'), s.get('market_total'), None, None,
                       'opening_line_snapshots', start)
            bundle(k, o.get('latest_seen_utc'), o.get('latest_market_spread'), o.get('latest_market_total'),
                   o.get('latest_ml_home'), o.get('latest_ml_away'), 'opening_line_snapshots', start)

        for c in (self.obj('data/clv_line_log.json').get('picks') or {}).values():
            k = f"{sport(c.get('sport'))}:{eid(c.get('event_id'))}"
            start = st.local_start(c.get('start_pt'))
            for prefix in ('pick_time', 'closing'):
                p = num(c.get(prefix + '_novig'))
                hp = None
                if p is not None:
                    if c.get('pick') == c.get('home'):
                        hp = p
                    elif c.get('pick') == c.get('away'):
                        hp = round(1.0 - p, 6)
                when = c.get(prefix + '_utc')
                bundle(k, when, c.get(prefix + '_home_spread'), c.get(prefix + '_total'), None, None,
                       'clv_line_log', start, hp=hp)

        for r in self.rows('data/live/market_latest.csv'):
            if r.get('provider') and r.get('provider') != 'espn:draftkings':
                continue
            k = f"{sport(r.get('sport'))}:{eid(r.get('event_id'))}"
            bundle(k, r.get('observed_utc'), r.get('spread_home'), r.get('total'), r.get('ml_home'),
                   r.get('ml_away'), 'market_latest', r.get('start_utc'))

        groups = {}
        for r in self.rows('data/live/odds_history.csv'):
            if r.get('provider') != 'espn:draftkings':
                continue
            k = f"{sport(r.get('sport'))}:{eid(r.get('event_id'))}"
            g = groups.setdefault((k, r.get('observed_utc')), {'start': r.get('start_utc')})
            m, sel = r.get('market'), r.get('selection')
            if m == 'spread' and sel == 'home':
                g['spread'] = r.get('line')
            elif m == 'spread' and sel == 'away' and 'spread' not in g and num(r.get('line')) is not None:
                g['spread'] = -num(r.get('line'))
            elif m == 'total':
                g['total'] = r.get('line')
            elif m == 'moneyline' and sel in ('home', 'away'):
                g['ml_' + sel] = r.get('american_odds')
        for (k, when), g in groups.items():
            bundle(k, when, g.get('spread'), g.get('total'), g.get('ml_home'), g.get('ml_away'),
                   'odds_history', g.get('start'))

        for lst in out.values():
            lst.sort(key=lambda q: q['time'])
        self.cache['_lines'] = out
        return out

    def add_picks(self, day):
        picks = self.picks(day)
        key = ('_added_picks', day)
        if key in self.cache:
            return
        self.cache[key] = True
        lines = self.lines()
        touched = set()
        for k, r in picks.items():
            t = ts(r.get('market_observed_utc'))
            start = st.local_start(r.get('start_pt'))
            if not t or not start or t >= start:
                continue
            for m, field in (('spread', 'market_home_spread'), ('total', 'market_total')):
                v = num(r.get(field))
                if v is not None:
                    lines.setdefault((k, m), []).append({'time': t, 'value': v, 'source': 'daily_picks'})
                    touched.add((k, m))
            h, a = num(r.get('market_ml_home')), num(r.get('market_ml_away'))
            if h is not None or a is not None:
                p = novig(h, a)
                q = {'time': t, 'value': p if p is not None else 'odds', 'source': 'daily_picks',
                     'home_odds': h, 'away_odds': a, 'home_prob': p}
                lines.setdefault((k, 'moneyline'), []).append(q)
                touched.add((k, 'moneyline'))
        for k in touched:
            lines[k].sort(key=lambda q: q['time'])


def git(root, *args):
    try:
        p = subprocess.run(['git', *args], cwd=str(root), capture_output=True, text=True, timeout=30)
        return p.stdout if p.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def normalize_alias(name):
    n = ss.norm_team(name)
    return ALIASES.get(n, name)


def match(g, start, candidates):
    sp = sport(g.get('sport'))
    a, h = normalize_alias(g.get('away')), normalize_alias(g.get('home'))
    found = st.find_game(sp, a, h, start, candidates)
    return found


def reversed_game(g, game):
    sp = sport(g.get('sport'))
    a, h = normalize_alias(g.get('away')), normalize_alias(g.get('home'))
    direct = st._team_score(a, game['away'], sp) + st._team_score(h, game['home'], sp)
    rev = st._team_score(a, game['home'], sp) + st._team_score(h, game['away'], sp)
    return rev > direct


def side_values(market, m):
    """Return canonical sides and their valid split percentages."""
    if not isinstance(m, dict) or not m.get('available'):
        return {}
    if not (st._pair(m.get('tickets_a'), m.get('tickets_b')) and st._pair(m.get('money_a'), m.get('money_b'))):
        return {}
    out = {}
    for z in ('a', 'b'):
        if market == 'total':
            side = (st.pick_side(m.get('side_' + z)) or '').lower()
            if not side:
                return {}
        else:
            side = 'away' if z == 'a' else 'home'
        t, d = num(m.get('tickets_' + z)), num(m.get('money_' + z))
        out[side] = {'tickets': t, 'money': d, 'gap': round(d - t, 2), 'source_label': str(m.get('side_' + z) or '')}
    return out if len(out) == 2 else {}


def fallback_line(market, side, info):
    label = info.get('source_label') or ''
    if market == 'spread':
        m = re.search(r'\(\s*([+-]?\d+(?:\.\d+)?)\s*\)', label)
        if m:
            return num(m.group(1))
        if re.search(r'\(\s*(pk|pick)\s*\)', label, re.I):
            return 0.0
    elif market == 'total':
        m = re.search(r'(\d+(?:\.\d+)?)', label)
        if m:
            return num(m.group(1))
    elif market == 'moneyline':
        m = re.search(r'([+-]\d{3,})', label)
        if m:
            return num(m.group(1))
    return None


def oriented(market, side, q):
    """Convert a canonical quote into the tracked side's line."""
    if not q:
        return None
    if market == 'spread':
        v = num(q.get('value'))
        if v is None:
            return None
        return {'line': v if side == 'home' else (-v if v else 0.0),
                'observed_utc': iso(q['time']), 'source': q['source']}
    if market == 'total':
        return {'line': num(q.get('value')), 'observed_utc': iso(q['time']), 'source': q['source']}
    odds = num(q.get('home_odds') if side == 'home' else q.get('away_odds'))
    p = num(q.get('home_prob'))
    if odds is None and p is None:
        return None
    return {'line': odds, 'probability': None if p is None else round(p if side == 'home' else 1 - p, 6),
            'observed_utc': iso(q['time']), 'source': q['source']}


def quote_at(data, k, market, side, cutoff, start):
    best = None
    for q in data.lines().get((k, market), []):
        if q['time'] > cutoff or q['time'] >= start:
            continue
        v = oriented(market, side, q)
        if v is None:
            continue
        # Prefer CLV data when two sources recorded the same observation time.
        if best is None or q['time'] > ts(best['observed_utc']) or (
                q['time'] == ts(best['observed_utc']) and (
                    (q['source'] == 'clv_line_log' and not (market == 'moneyline' and v.get('line') is None
                                                          and best.get('line') is not None))
                    or (market == 'moneyline' and best.get('line') is None and v.get('line') is not None))):
            best = v
    if market == 'moneyline' and best is not None and (best.get('line') is None or best.get('probability') is None):
        # CLV stores probabilities; recover the actual price only from the identical observation.
        for q in reversed(data.lines().get((k, market), [])):
            if q['time'] != ts(best['observed_utc']):
                continue
            v = oriented(market, side, q)
            if v:
                for f in ('line', 'probability'):
                    if best.get(f) is None and v.get(f) is not None:
                        best[f] = v[f]
    return best


def opener(data, k, market, side, cutoff):
    o = (data.obj('data/opening_line_snapshots.json').get('games') or {})
    sp, event = k.split(':', 1)
    rec = o.get(k)
    if rec is None:
        rec = next((v for v in o.values() if sport(v.get('sport')) == sp and eid(v.get('event_id')) == event), None)
    if not rec:
        return None
    first = ts(rec.get('first_seen_utc'))
    if not first or first > cutoff:
        return None
    if market == 'spread':
        v = num(rec.get('opener_market_spread'))
    elif market == 'total':
        v = num(rec.get('opener_market_total'))
    else:
        h, a = num(rec.get('opener_ml_home')), num(rec.get('opener_ml_away'))
        q = {'time': first, 'value': novig(h, a), 'source': 'locked_opener',
             'home_odds': h, 'away_odds': a, 'home_prob': novig(h, a)}
        return oriented(market, side, q)
    when = first
    if v is None:
        for s in rec.get('snapshots') or []:
            t = ts(s.get('observed_utc'))
            x = num(s.get('market_spread' if market == 'spread' else 'market_total'))
            if t and t <= cutoff and x is not None:
                v, when = x, t
                break
    if v is None:
        return None
    return oriented(market, side, {'time': when, 'value': v, 'source': 'locked_opener'})


def favorable(market, side, before, after):
    """Positive when the market moved in the direction of the tracked side."""
    if not before or not after:
        return None
    if market == 'moneyline':
        a, b = num(before.get('probability')), num(after.get('probability'))
        if a is None or b is None:
            # Only compare like with like: raw implied probabilities on both ends.
            a, b = implied(before.get('line')), implied(after.get('line'))
        if a is None or b is None:
            return None
        return round((b - a) * 100.0, 2)
    a, b = num(before.get('line')), num(after.get('line'))
    if a is None or b is None:
        return None
    if market == 'spread':
        return round(a - b, 2)
    return round((b - a) if side == 'over' else (a - b), 2)


def detect(market, values, lines, opens):
    """Return detected sides and their signal types."""
    out = {}
    if len(values) != 2:
        return out
    for side, v in values.items():
        other = next(s for s in values if s != side)
        types = []
        if v['gap'] >= GAP_THRESHOLD - 1e-9:
            types.append('gap')
        threshold = {'spread': RLM_SPREAD, 'total': RLM_TOTAL}.get(market)
        if threshold is not None and v['tickets'] < values[other]['tickets']:
            move = favorable(market, side, opens.get(side), lines.get(side))
            if move is not None and move >= threshold - 1e-9:
                types.append('rlm')
        if types:
            out[side] = types
    return out


def side_name(game, side):
    if side in ('over', 'under'):
        return side.capitalize()
    return str(game.get(side) or side)


def line_text(market, name, line):
    v = num(line)
    if market == 'moneyline':
        return name + (' ML' if v is None else f' ML {v:+g}')
    if v is None:
        return name + ' (line unavailable)'
    if market == 'spread':
        return f'{name} {v:+g}' if v else f'{name} PK'
    return f'{name} {v:g}'


def qiso_view(r, game, market, side, current):
    """Directional QISO value/lean from the injury-adjusted daily picks row."""
    if not r:
        return {'agreement': 'none', 'side': None, 'label': 'No QISO forecast', 'qualified': False}
    from qiso import phase1_rules as p1
    from qiso.market_disagree import warning, market_for_pick

    flag_md, md_reason = warning(r)
    chosen = None
    edge = None
    qualified = False
    flags = []
    if market == 'moneyline':
        pick = str(r.get('pick') or '')
        pp = num(r.get('pick_prob'))
        ph = num(r.get('p_home'))
        if ph is None and pp is not None:
            if pick == game['home']:
                ph = pp
            elif pick == game['away']:
                ph = 1 - pp
        hp = novig(r.get('market_ml_home'), r.get('market_ml_away'))
        if hp is None:
            mp = market_for_pick(r)
            if mp is not None:
                if pick == game['home']:
                    hp = mp
                elif pick == game['away']:
                    hp = 1 - mp
        if ph is not None and hp is not None:
            eh = round((ph - hp) * 100.0, 2)
            chosen = 'home' if eh > 0 else 'away' if eh < 0 else None
            edge = abs(eh)
            benched = truth(r.get('benched_segment'))
            qualified = bool(chosen and edge >= p1.MIN_EDGE_PTS - 1e-9 and not flag_md and not benched
                             and (pick != game.get(chosen) or 'edge_gate_passed' not in r
                                  or truth(r.get('edge_gate_passed'))))
            if benched:
                flags.append('benched segment')
        elif pick in (game['home'], game['away']):
            chosen = 'home' if pick == game['home'] else 'away'
    elif market == 'spread':
        model = num(r.get('model_home_spread'))
        mk = num(r.get('market_home_spread'))
        cur = num((current or {}).get('line'))
        if cur is not None:
            mk = cur if side == 'home' else -cur
        if model is not None and mk is not None:
            chosen = 'home' if model < mk - 1e-9 else 'away' if model > mk + 1e-9 else None
            if chosen:
                a = str(r.get('ats_lean') or '')
                # Spread leans remain leans: the existing numeric edge gate is for moneylines.
                if a.startswith('PASS'):
                    flags.append('QISO passed on the spread')
    elif market == 'total':
        model = num(r.get('model_total'))
        mk = num((current or {}).get('line'))
        if mk is None:
            mk = num(r.get('market_total'))
        if model is not None and mk is not None:
            chosen = 'over' if model > mk + 1e-9 else 'under' if model < mk - 1e-9 else None
        ou = str(r.get('over_under_pick') or '').strip().lower()
        explicit = 'over' if ou.startswith('over') else 'under' if ou.startswith('under') else None
        if chosen is None and explicit:
            chosen = explicit
        benched = truth(r.get('benched_total_segment'))
        qualified = bool(chosen and explicit == chosen and not benched)
        if benched:
            flags.append('benched total segment')
        elif not explicit:
            flags.append('no official QISO total play')

    if flag_md:
        flags.append('market disagreement' + (f': {md_reason}' if md_reason else ''))
        qualified = False
    if str(r.get('sport_status') or 'active') not in ('active', '', 'nan'):
        flags.append('sport inactive')
        qualified = False

    if chosen is None:
        agreement = 'none'
    else:
        agreement = 'agrees' if chosen == side else 'disagrees'
    if chosen is None:
        label = 'No QISO lean'
    else:
        name = side_name(game, chosen)
        label = f'{name} value' if market == 'moneyline' else name
        if market == 'moneyline' and edge is not None:
            label += f' (+{edge:.1f} pts)'
    return {
        'agreement': agreement,
        'side': chosen,
        'label': label,
        'qualified': qualified,
        'winner_pick': str(r.get('pick') or ''),
        'edge_pts': round(edge, 2) if edge is not None else None,
        'flags': flags,
        'injury_status': str(r.get('inj_status') or ''),
    }


def signal_type(types):
    s = set(types)
    if {'gap', 'rlm'} <= s:
        return 'both'
    return 'gap' if 'gap' in s else 'rlm'


def find_existing(signals, key, source_event, sp, market, side, start):
    if key in signals:
        return key
    for k, s in signals.items():
        if s.get('sport', '').lower() != sp or s.get('market') != market or s.get('side') != side:
            continue
        t = ts(s.get('start_utc'))
        if source_event and s.get('source_event') == source_event and t and abs((t - start).total_seconds()) < 6 * 3600:
            return k
    return None


def capture(log, data, splits, day, now, source='refresh', historical=False):
    """Add or update pregame signals. The first recorded line and QISO view never change."""
    signals = log['signals']
    fetched = ts((splits or {}).get('fetched_at_utc'))
    stats = {'added': 0, 'updated': 0, 'unmatched': 0, 'skipped_started': 0}
    if not fetched:
        return dict(stats, splits='unavailable')
    if fetched > now + timedelta(minutes=5) or now - fetched > MAX_AGE:
        return dict(stats, splits='stale or invalid')

    data.add_picks(day)
    picks = data.picks(day)
    candidates = data.candidates(day)
    status = (splits or {}).get('status') or {}
    live = {}
    for g in data.obj('data/live/live_status.json').get('games') or []:
        live[f"{sport(g.get('sport'))}:{eid(g.get('event_id'))}"] = g

    for original in (splits or {}).get('games') or []:
        sp = sport(original.get('sport'))
        start = ts(original.get('start_utc'))
        if not start or pt_day(start) != day:
            continue
        captured = ts(original.get('_captured_at_utc')) or fetched
        if captured > now + timedelta(minutes=5) or now - captured > MAX_AGE:
            continue
        if str(status.get(sp, '')).startswith('failed') and not historical:
            # The split fetcher retains old data after a failure; do not treat it as a new observation.
            continue
        found = match(original, start, candidates)
        if found:
            game = dict(found)
            g = ss._oriented(original, reversed_game(original, game))
            k = game['key']
            event = game['event_id']
            canonical_start = ts(game['start_utc']) or start
        else:
            stats['unmatched'] += 1
            # Preserve already recorded orientation if a later run temporarily loses the match.
            g = original
            source_event = str(original.get('source_event') or f"{original.get('away')}|{original.get('home')}|{iso(start)}")
            event = 'source:' + source_event
            k = f'{sp}:{event}'
            game = {'key': k, 'sport': sp, 'event_id': event, 'away': original.get('away'),
                    'home': original.get('home'), 'start_utc': iso(start)}
            canonical_start = start
        r = picks.get(k)
        cutoff_start = min(start, canonical_start)

        started = now >= cutoff_start
        if historical:
            # Backfill uses only observations that were themselves captured before the start.
            started = captured >= cutoff_start
        state = str((live.get(k) or {}).get('state') or '').lower()
        if not historical and (state in ('in', 'post') or str((r or {}).get('game_state') or '').lower()
                               in ('in', 'post', 'final', 'finished')):
            started = True
        if started or captured >= cutoff_start:
            stats['skipped_started'] += 1
            continue

        observed = captured if historical else now
        for market in ('spread', 'total', 'moneyline'):
            split = (g.get('markets') or {}).get(market) or {}
            values = side_values(market, split)
            if not values:
                continue
            lines, opens = {}, {}
            for side, v in values.items():
                q = quote_at(data, k, market, side, observed, cutoff_start) if found else None
                if q is None:
                    vline = fallback_line(market, side, v)
                    if vline is not None:
                        q = {'line': vline, 'observed_utc': iso(captured), 'source': 'scoresandodds'}
                lines[side] = q
                opens[side] = opener(data, k, market, side, observed) if found else None
            detected = detect(market, values, lines, opens)

            for side, v in values.items():
                key = f'{k}|{market}|{side}'
                source_event = str(original.get('source_event') or '')
                existing_key = find_existing(signals, key, source_event, sp, market, side, canonical_start)
                if existing_key:
                    e = signals[existing_key]
                    if e.get('side') != side:
                        continue
                    if e.get('matched') and not found:
                        # Avoid changing orientation when the ESPN match is temporarily unavailable.
                        continue
                    # Attach an ESPN event if the first observation could not be matched.
                    if not e.get('matched') and found:
                        e.update(event_id=event, matched=True, away=game['away'], home=game['home'])
                        e['label'] = line_text(market, side_name(game, side), (e.get('line') or {}).get('line'))
                        if key != existing_key and key not in signals:
                            signals[key] = signals.pop(existing_key)
                    if ts(e.get('last_seen_utc')) and observed < ts(e['last_seen_utc']):
                        continue
                    before = json.dumps(e, sort_keys=True)
                    active = side in detected
                    e['active'] = active
                    e['last_checked_utc'] = iso(observed)
                    if active:
                        e['last_seen_utc'] = iso(observed)
                        types = list(dict.fromkeys(list(e.get('signal_types') or []) + detected[side]))
                        if set(types) != set(e.get('signal_types') or []):
                            e['signal_types'] = types
                            e['signal_type'] = signal_type(types)
                            e['type_updated_utc'] = iso(observed)
                    e['latest_splits'] = {f: v[f] for f in ('tickets', 'money', 'gap')}
                    e['latest_qiso'] = qiso_view(r, game, market, side, lines[side])
                    if json.dumps(e, sort_keys=True) != before:
                        stats['updated'] += 1
                    continue
                if side not in detected:
                    continue
                types = detected[side]
                name = side_name(game, side)
                qv = qiso_view(r, game, market, side, lines[side])
                signals[key] = {
                    'event_id': event,
                    'matched': bool(found),
                    'source_event': source_event,
                    'sport': sp.upper(),
                    'away': game['away'],
                    'home': game['home'],
                    'date': day,
                    'start_utc': iso(cutoff_start),
                    'market': market,
                    'side': side,
                    'label': line_text(market, name, (lines[side] or {}).get('line')),
                    'signal_type': signal_type(types),
                    'signal_types': list(types),
                    'tickets': v['tickets'],
                    'money': v['money'],
                    'gap': v['gap'],
                    'line': lines[side],
                    'opener': opens[side],
                    'move_from_opener': favorable(market, side, opens[side], lines[side]),
                    'qiso_agrees': (True if qv['agreement'] == 'agrees' else
                                    False if qv['agreement'] == 'disagrees' else None),
                    'qiso': qv,
                    'first_seen_utc': iso(observed),
                    'splits_fetched_utc': iso(captured),
                    'last_seen_utc': iso(observed),
                    'source': source,
                    'active': True,
                    'result': 'pending',
                    'closing': None,
                    'clv': None,
                }
                stats['added'] += 1
    return stats


def result_for(e, home_score, away_score):
    m, side = e['market'], e['side']
    if m == 'moneyline':
        diff = home_score - away_score if side == 'home' else away_score - home_score
    else:
        line = num((e.get('line') or {}).get('line'))
        if line is None:
            return None
        if m == 'spread':
            own, other = (home_score, away_score) if side == 'home' else (away_score, home_score)
            diff = own + line - other
        elif m == 'total':
            total = home_score + away_score
            diff = total - line if side == 'over' else line - total
        else:
            return None
    return 'win' if diff > 1e-9 else 'loss' if diff < -1e-9 else 'push'


def load_finals(data, entries):
    finals = {}
    wanted = {(sport(e['sport']), str(e['event_id'])) for e in entries if e.get('matched')}
    sports = sorted({sp for sp, _ in wanted})
    for sp in sports:
        for folder in ('espn_cache', 'espn_recent'):
            name = f'data/{folder}/{sp}.csv'
            for r in data.rows(name):
                k = (sp, eid(r.get('event_id')))
                if k not in wanted:
                    continue
                h, a = num(r.get('home_score')), num(r.get('away_score'))
                if h is not None and a is not None:
                    finals[k] = {'home_score': h, 'away_score': a, 'home': r.get('home_name'),
                                 'away': r.get('away_name'), 'source': name}
    for g in data.obj('data/live/live_status.json').get('games') or []:
        k = (sport(g.get('sport')), eid(g.get('event_id')))
        status = str(g.get('status') or '')
        if k in wanted and g.get('completed') and not any(x in status for x in ('CANCELED', 'CANCELLED', 'POSTPONED')):
            h, a = num(g.get('home_score')), num(g.get('away_score'))
            if h is not None and a is not None:
                finals[k] = {'home_score': h, 'away_score': a, 'home': g.get('home_name'),
                             'away': g.get('away_name'), 'source': 'data/live/live_status.json'}
    return finals


def grade(log, data, now):
    entries = list(log['signals'].values())
    pending = [e for e in entries if e.get('result') not in FINAL]
    if not pending:
        return {'graded': 0, 'pending': 0}
    finals = load_finals(data, pending)

    # Reattach signals that were unmatched when first recorded.
    for e in pending:
        if e.get('matched'):
            continue
        g = {'sport': sport(e['sport']), 'away': e['away'], 'home': e['home']}
        found = st.find_game(g['sport'], normalize_alias(e['away']), normalize_alias(e['home']),
                             ts(e['start_utc']), data.candidates(e['date']))
        if found:
            # Settling unmatched reversed games would invert teams; only attach matching orientation.
            if not reversed_game(g, found):
                e.update(event_id=found['event_id'], matched=True, away=found['away'], home=found['home'])
                finals.update(load_finals(data, [e]))

    graded = 0
    ledger = None
    days = set()
    for e in pending:
        start = ts(e.get('start_utc'))
        first = ts(e.get('first_seen_utc'))
        if not start or not first:
            continue
        if e.get('matched'):
            if e['date'] not in days:
                data.add_picks(e['date'])
                days.add(e['date'])
            k = f"{sport(e['sport'])}:{e['event_id']}"
            q = quote_at(data, k, e['market'], e['side'], min(now, start - timedelta(microseconds=1)), start)
            if q and ts(q['observed_utc']) >= first:
                old = e.get('closing')
                if not old or ts(q['observed_utc']) >= ts(old['observed_utc']):
                    e['closing'] = q

        if now < start or not e.get('matched'):
            continue
        k = (sport(e['sport']), str(e['event_id']))
        final = finals.get(k)
        result = None
        if final:
            h, a = final['home_score'], final['away_score']
            if final.get('home') and final.get('away') and final['home'] == e.get('away') and final['away'] == e.get('home'):
                h, a = a, h
            result = result_for(e, h, a)
            if result:
                e['final_score'] = {'away': a, 'home': h}
                e['result_source'] = final['source']
        elif e['market'] == 'moneyline':
            if ledger is None:
                ledger = {(sport(r.get('sport')), str(r.get('id'))): r
                          for r in data.obj('data/record_ledger.json').get('records') or []}
            rec = ledger.get(k)
            if rec and rec.get('outcome') in (0, 1, 2):
                outcome = rec['outcome']
                winner = 'home' if outcome == 0 else 'away' if outcome == 2 else None
                result = 'push' if winner is None else 'win' if winner == e['side'] else 'loss'
                e['result_source'] = 'data/record_ledger.json'
        if not result:
            continue
        e['result'] = result
        e['graded_at_utc'] = iso(now)
        update_clv(e)
        graded += 1
    for e in pending:
        if e.get('result') not in FINAL:
            update_clv(e, provisional=True)
    return {'graded': graded, 'pending': sum(e.get('result') not in FINAL for e in log['signals'].values())}


def update_clv(e, provisional=False):
    close = e.get('closing')
    basis = None
    if close:
        basis = close
    delta = favorable(e['market'], e['side'], e.get('line'), basis)
    if provisional:
        if close and delta is not None:
            e['latest_clv'] = delta
        return
    if delta is None:
        e['clv'] = None
        return
    e.pop('latest_clv', None)
    threshold = 0.05 if e['market'] == 'moneyline' else 1e-9
    e['clv'] = {
        'value': delta,
        'unit': 'prob_pts' if e['market'] == 'moneyline' else 'pts',
        'status': 'beat' if delta > threshold else 'worse' if delta < -threshold else 'unchanged',
        'closing_line': basis.get('line'),
        'closing_probability': basis.get('probability'),
        'observed_utc': basis.get('observed_utc'),
        'source': basis.get('source'),
    }


def merge(log, other):
    """Merge hosted and local logs without duplicating event/market/side entries."""
    added = 0
    if not isinstance(other, dict) or not isinstance(other.get('signals'), dict):
        raise ValueError('invalid sharp-signal history')
    signals = log['signals']
    for key, incoming in other['signals'].items():
        if not isinstance(incoming, dict):
            continue
        required = ('event_id', 'sport', 'market', 'side', 'start_utc', 'first_seen_utc', 'date', 'signal_type')
        if any(f not in incoming for f in required):
            continue
        start, first = ts(incoming['start_utc']), ts(incoming['first_seen_utc'])
        if not start or not first or first >= start:
            continue
        found = find_existing(signals, key, incoming.get('source_event'), sport(incoming['sport']),
                              incoming['market'], incoming['side'], start)
        if not found:
            signals[key] = copy.deepcopy(incoming)
            added += 1
            continue
        local = signals[found]
        a, b = local, copy.deepcopy(incoming)
        if first < ts(local['first_seen_utc']):
            a, b = b, local
        combined = copy.deepcopy(a)
        types = list(dict.fromkeys(list(a.get('signal_types') or []) + list(b.get('signal_types') or [])))
        combined['signal_types'] = types
        combined['signal_type'] = signal_type(types)
        ca, cb = a.get('closing'), b.get('closing')
        if cb and (not ca or ts(cb['observed_utc']) > ts(ca['observed_utc'])):
            combined['closing'] = copy.deepcopy(cb)
        if a.get('result') not in FINAL and b.get('result') in FINAL and a.get('line') == b.get('line'):
            for f in ('result', 'graded_at_utc', 'final_score', 'result_source', 'clv'):
                if f in b:
                    combined[f] = copy.deepcopy(b[f])
        if combined.get('result') in FINAL:
            update_clv(combined)
        ta = ts(a.get('last_checked_utc')) or ts(a.get('last_seen_utc')) or ts(a['first_seen_utc'])
        tb = ts(b.get('last_checked_utc')) or ts(b.get('last_seen_utc')) or ts(b['first_seen_utc'])
        if tb and ta and tb > ta:
            for f in ('active', 'last_seen_utc', 'last_checked_utc', 'latest_splits', 'latest_qiso'):
                if f in b:
                    combined[f] = copy.deepcopy(b[f])
        if not combined.get('matched') and b.get('matched'):
            for f in ('matched', 'event_id', 'away', 'home'):
                combined[f] = b.get(f)
        signals[found] = combined
    return added


def fetch_live():
    req = Request(LIVE_URL, headers={'User-Agent': 'qiso-sharp-tracker', 'Accept': 'application/json'})
    with urlopen(req, timeout=8) as resp:
        return json.loads(resp.read(30_000_000).decode('utf-8'))


def fresh_splits(saved, timeout=8):
    def one(sp):
        page = st.fetch_html(ss.source_url(sp))
        games = ss.parse_consensus_html(page, sp)
        captured = iso(now_utc())
        for g in games:
            g['_captured_at_utc'] = captured
        return games

    pool = ThreadPoolExecutor(max_workers=len(ss.LEAGUE_PATHS))
    futures = {pool.submit(one, sp): sp for sp in ss.LEAGUE_PATHS}
    done, _ = wait(futures, timeout=timeout)
    pool.shutdown(wait=False, cancel_futures=True)
    games, status = [], {}
    saved_at = (saved or {}).get('fetched_at_utc')
    saved_status = (saved or {}).get('status') or {}
    successful = 0
    for f, sp in futures.items():
        result = None
        if f in done:
            try:
                result = f.result()
            except Exception:
                result = None
        if result is not None:
            games.extend(result)
            status[sp] = 'ok'
            successful += 1
        else:
            for g in (saved or {}).get('games') or []:
                if sport(g.get('sport')) == sp:
                    if not str(saved_status.get(sp, '')).startswith('failed'):
                        gg = dict(g)
                        gg['_captured_at_utc'] = saved_at
                        games.append(gg)
            status[sp] = 'saved fallback'
    if not successful:
        return saved
    return {'fetched_at_utc': iso(now_utc()), 'games': games, 'status': status}


def persist(root, log, before, now):
    compare = {k: v for k, v in log.items() if k != 'updated_utc'}
    if compare != before or not (Path(root) / LOG_FILE).exists():
        log['updated_utc'] = iso(now)
        save(root, log)


def run(day=None, root=ROOT, source='refresh', now=None, splits=None, fetch=False, sync=False):
    root = Path(root)
    now = ts(now) or now_utc()
    today = pt_day(now)
    day = day or today
    saved = (Data(root).obj('data/public_splits.json').get('live_splits') or {})
    remote = None
    sync_result = None
    if sync and not os.environ.get('RENDER'):
        try:
            remote = fetch_live()
            sync_result = 'ok'
        except Exception as exc:
            sync_result = f'failed: {type(exc).__name__}'
    if splits is None:
        splits = saved
        if fetch and day == today and not offline():
            try:
                splits = fresh_splits(saved)
            except Exception:
                splits = saved

    with locked(root):
        log = read_log(root)
        before = copy.deepcopy({k: v for k, v in log.items() if k != 'updated_utc'})
        synced = 0
        if remote is not None:
            try:
                synced = merge(log, remote)
            except Exception as exc:
                sync_result = f'failed: {type(exc).__name__}'
        # Fetching can take a few seconds; recheck the clock so a game cannot start mid-capture.
        if fetch:
            now = max(now, now_utc()) if day == today and abs((now_utc() - now).total_seconds()) < 120 else now
        data = Data(root)
        out = {'day': day}
        if day == pt_day(now):
            out.update(capture(log, data, splits, day, now, source=source))
        else:
            out['capture'] = 'skipped: not the current Pacific day'
        out.update(grade(log, data, now))
        out['total'] = len(log['signals'])
        if sync_result is not None:
            out['live_sync'] = sync_result
            out['synced'] = synced
        persist(root, log, before, now)
        return out


def offline():
    return os.environ.get('QISO_OFFLINE', '').lower() in ('1', 'true', 'on')


def totals_as_splits(snapshot):
    games = []
    for g in snapshot.get('games') or []:
        if not g.get('available'):
            continue
        line = num(g.get('line'))
        total = {
            'available': True,
            'side_a': f'Over (o{line:g})' if line is not None else 'Over',
            'side_b': f'Under (u{line:g})' if line is not None else 'Under',
            'tickets_a': g.get('over_bets'), 'tickets_b': g.get('under_bets'),
            'money_a': g.get('over_money'), 'money_b': g.get('under_money'),
        }
        games.append({'sport': g.get('sport'), 'source_event': g.get('source_event'),
                      'away': g.get('away'), 'home': g.get('home'), 'start_utc': g.get('start_utc'),
                      'markets': {'total': total}, '_captured_at_utc': g.get('captured_at_utc')})
    return {'fetched_at_utc': snapshot.get('captured_at_utc'), 'games': games, 'status': {}}


def backfill(root=ROOT, now=None):
    """Replay saved pregame split history in chronological order, then capture today."""
    root = Path(root)
    now = ts(now) or now_utc()
    commits = (git(root, 'log', '--reverse', '--format=%H', '--', 'data/public_splits.json') or '').split()
    events = []
    seen = set()
    for c in commits:
        d = Data(root, c)
        live = d.obj('data/public_splits.json').get('live_splits') or {}
        t = ts(live.get('fetched_at_utc'))
        if t and t <= now and iso(t) not in seen:
            seen.add(iso(t))
            events.append((t, c, live))
    current = Data(root)
    live = current.obj('data/public_splits.json').get('live_splits') or {}
    t = ts(live.get('fetched_at_utc'))
    if t and t <= now and iso(t) not in seen:
        events.append((t, None, live))

    extra = []
    commit_times = {c: (git(root, 'show', '-s', '--format=%cI', c) or '').strip() for c in commits}
    for snap in st.load_history(root / 'data' / 'sharp_totals'):
        t = ts(snap.get('captured_at_utc'))
        if t and t <= now:
            # A split can be captured during a daily run and committed shortly afterward.
            # Use the first commit on or after capture, without reaching into later days.
            same = [c for c in commits if (ts(commit_times.get(c)) or now) >= t
                    and pt_day(ts(commit_times[c])) == pt_day(t)]
            prior = [c for c in commits if (ts(commit_times.get(c)) or now) <= t]
            chosen = same[0] if same else (None if pt_day(t) == pt_day(now) else (prior[-1] if prior else None))
            extra.append((t, chosen, totals_as_splits(snap)))
    events.extend(extra)
    events.sort(key=lambda x: x[0])

    with locked(root):
        log = read_log(root)
        before = copy.deepcopy({k: v for k, v in log.items() if k != 'updated_utc'})
        views = {}
        added = 0
        days = set()
        for t, c, splits in events:
            day = pt_day(t)
            if c not in views:
                views[c] = Data(root, c) if c else current
            # Later commits may contain the same day's schedule; use them only to identify games,
            # never to supply historical lines or predictions.
            data = views[c]
            result = capture(log, data, splits, day, t, source='backfill', historical=True)
            added += result['added']
            days.add(day)
        graded = grade(log, current, now)
        log['backfill'] = {
            'split_dates': sorted(days),
            'note': 'Replayed from saved pregame ScoresAndOdds splits in Git history and Sharp Totals history.',
        }
        persist(root, log, before, now)
    return {'added': added, 'snapshots': len(events), 'split_dates': sorted(days), **graded}


def agreement(e):
    return {True: 'agrees', False: 'disagrees'}.get(e.get('qiso_agrees'), 'none')


def summarize(entries):
    s = {'signals': len(entries), 'win': 0, 'loss': 0, 'push': 0, 'pending': 0,
         'beat': 0, 'unchanged': 0, 'worse': 0}
    for e in entries:
        r = e.get('result')
        if r in FINAL:
            s[r] += 1
        else:
            s['pending'] += 1
        c = (e.get('clv') or {}).get('status')
        if r in FINAL and c in ('beat', 'unchanged', 'worse'):
            s[c] += 1
    decided = s['win'] + s['loss']
    clv_n = s['beat'] + s['unchanged'] + s['worse']
    s['graded'] = decided + s['push']
    s['hit_rate'] = round(100.0 * s['win'] / decided, 1) if decided else None
    s['clv_n'] = clv_n
    s['clv_rate'] = round(100.0 * s['beat'] / clv_n, 1) if clv_n else None
    return s


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--day')
    ap.add_argument('--backfill', action='store_true')
    ap.add_argument('--sync-live', action='store_true')
    ap.add_argument('--fetch', action='store_true')
    args = ap.parse_args(argv)
    out = {}
    try:
        if args.backfill:
            out['backfill'] = backfill()
        out['current'] = run(args.day, source='daily', fetch=args.fetch, sync=args.sync_live)
    except Exception as exc:
        out['error'] = f'{type(exc).__name__}: {exc}'
        print(json.dumps(out, indent=1))
        return 1
    print(json.dumps(out, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

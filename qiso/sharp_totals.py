"""Sharp Totals: display-only Over/Under betting splits with daily append-only history.

Never changes QISO picks. A side is the sharp side when its share of money exceeds its share
of bets. Missing, even, invalid, or stale splits produce "No signal".
"""
from __future__ import annotations

import argparse
import csv
import fcntl
import html
import json
import math
import os
import queue
import re
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from qiso import sharp_splits as ss

ROOT = Path(__file__).resolve().parents[1]
PT = ZoneInfo('America/Los_Angeles')
LIVE_HISTORY_URL = 'https://qiso-forecasting.onrender.com/api/sharp-totals?history=1'
REQUEST_TIMEOUT = 5
TOTAL_TIMEOUT = 8
MAX_AGE = timedelta(hours=24)
WEB_REFRESH_SECONDS = 1800
_THREAD_LOCK = threading.RLock()
_CACHE: Dict[str, Any] = {}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_time(v: Any) -> Optional[datetime]:
    try:
        d = datetime.fromisoformat(str(v).replace('Z', '+00:00'))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def local_start(v: Any) -> Optional[datetime]:
    try:
        return datetime.strptime(str(v)[:16], '%Y-%m-%d %H:%M').replace(tzinfo=PT).astimezone(timezone.utc)
    except Exception:
        return None


def store_dir(root: Optional[Path] = None) -> Path:
    if root is None and os.environ.get('QISO_SHARP_TOTALS_DIR'):
        return Path(os.environ['QISO_SHARP_TOTALS_DIR'])
    return Path(root or ROOT) / 'data' / 'sharp_totals'


def sport_name(v: Any) -> str:
    s = str(v or '').strip().lower()
    return {'ncaaf': 'cfb', 'ncaab': 'cbb', 'epl': 'soccer'}.get(s, s)


def pick_side(v: Any) -> Optional[str]:
    m = re.match(r'\s*(over|under)\b', str(v or ''), re.I)
    return m.group(1).capitalize() if m else None


def _pair(a: Any, b: Any) -> bool:
    try:
        x, y = float(a), float(b)
        return (math.isfinite(x) and math.isfinite(y) and 0 <= x <= 100 and 0 <= y <= 100
                and 98 <= x + y <= 102)
    except (TypeError, ValueError):
        return False


def fetch_html(url: str) -> str:
    req = Request(url, headers={'User-Agent': ss.UA, 'Accept': 'text/html'})
    with urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
        return resp.read(5_000_000).decode('utf-8', 'replace')


def normalize_game(g: Dict[str, Any], captured: datetime) -> Optional[Dict[str, Any]]:
    start = parse_time(g.get('start_utc'))
    if not start or captured >= start:
        return None
    m = (g.get('markets') or {}).get('total') or {}
    out = {
        'sport': sport_name(g.get('sport')),
        'source_event': str(g.get('source_event') or ''),
        'away': str(g.get('away') or ''),
        'home': str(g.get('home') or ''),
        'start_utc': start.isoformat(),
        'captured_at_utc': captured.isoformat(),
        'available': False,
    }
    if not m.get('available'):
        return out
    sides = {}
    for z in ('a', 'b'):
        side = pick_side(m.get('side_' + z))
        if side:
            sides[side.lower()] = z
    if set(sides) != {'over', 'under'}:
        return out
    o, u = sides['over'], sides['under']
    if not (_pair(m.get('tickets_' + o), m.get('tickets_' + u)) and
            _pair(m.get('money_' + o), m.get('money_' + u))):
        return out
    line = re.search(r'(\d+(?:\.\d+)?)', str(m.get('side_' + o) or ''))
    out.update(
        available=True,
        line=float(line.group(1)) if line else None,
        over_bets=float(m['tickets_' + o]),
        under_bets=float(m['tickets_' + u]),
        over_money=float(m['money_' + o]),
        under_money=float(m['money_' + u]),
    )
    return out


def fetch_current(fetch=None, total_timeout: float = TOTAL_TIMEOUT):
    """Fetch all five leagues concurrently with a hard overall deadline."""
    fetch = fetch or fetch_html
    q: queue.Queue = queue.Queue()

    def worker(sport: str):
        try:
            parsed = ss.parse_consensus_html(fetch(ss.source_url(sport)), sport)
            q.put((sport, parsed, None, now_utc()))
        except Exception as exc:
            q.put((sport, [], f'{type(exc).__name__}: {exc}'[:200], now_utc()))

    for sport in ss.LEAGUE_PATHS:
        threading.Thread(target=worker, args=(sport,), daemon=True).start()
    deadline = time.monotonic() + total_timeout
    games: List[Dict[str, Any]] = []
    status: Dict[str, str] = {}
    while len(status) < len(ss.LEAGUE_PATHS):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            sport, parsed, error, captured = q.get(timeout=remaining)
        except queue.Empty:
            break
        if error:
            status[sport] = 'failed: ' + error
            continue
        kept = []
        for g in parsed:
            try:
                n = normalize_game(g, captured)
                if n:
                    kept.append(n)
            except Exception:
                continue
        games.extend(kept)
        status[sport] = f'ok ({len(kept)} pregame games)' if parsed else 'empty (0 games)'
    for sport in ss.LEAGUE_PATHS:
        status.setdefault(sport, 'failed: timeout')
    return games, status


@contextmanager
def locked(directory: Path):
    directory.mkdir(parents=True, exist_ok=True)
    with _THREAD_LOCK:
        fd = os.open(str(directory), os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)


def _read_day(path: Path, strict: bool = False) -> Dict[str, Any]:
    try:
        st = path.stat()
    except FileNotFoundError:
        return {'date': path.stem, 'snapshots': []}
    key = str(path)
    sig = (st.st_mtime_ns, st.st_size, st.st_ino)
    hit = _CACHE.get(key)
    if hit and hit[0] == sig:
        return hit[1]
    try:
        d = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(d, dict) or not isinstance(d.get('snapshots'), list):
            raise ValueError('invalid Sharp Totals history')
    except Exception:
        if strict:
            raise
        return {'date': path.stem, 'snapshots': []}
    _CACHE[key] = (sig, d)
    return d


def _write_day(path: Path, data: Dict[str, Any]):
    fd, tmp = tempfile.mkstemp(prefix='.sharp-', suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
            f.write('\n')
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _day_files(directory: Path) -> List[Path]:
    if not directory.is_dir():
        return []
    return sorted(p for p in directory.glob('????-??-??.json') if re.fullmatch(r'\d{4}-\d{2}-\d{2}', p.stem))


def load_history(directory: Optional[Path] = None, since: Optional[str] = None) -> List[Dict[str, Any]]:
    directory = Path(directory or store_dir())
    out = []
    for p in _day_files(directory):
        if since and p.stem < since:
            continue
        out.extend(s for s in _read_day(p)['snapshots'] if isinstance(s, dict))
    return sorted(out, key=lambda s: str(s.get('captured_at_utc') or ''))


def merge_snapshots(snapshots: List[Dict[str, Any]], directory: Optional[Path] = None) -> int:
    directory = Path(directory or store_dir())
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for s in snapshots:
        if not isinstance(s, dict) or not s.get('id') or not isinstance(s.get('games'), list):
            continue
        t = parse_time(s.get('captured_at_utc'))
        if not t:
            continue
        groups.setdefault(t.astimezone(PT).date().isoformat(), []).append(s)
    if not groups:
        return 0
    added = 0
    with locked(directory):
        for day, items in groups.items():
            path = directory / f'{day}.json'
            old = _read_day(path, strict=True)
            existing = list(old['snapshots'])
            ids = {s.get('id') for s in existing if isinstance(s, dict)}
            changed = False
            for s in items:
                if s['id'] not in ids:
                    existing.append(s)
                    ids.add(s['id'])
                    added += 1
                    changed = True
            if changed:
                existing.sort(key=lambda s: str(s.get('captured_at_utc') or ''))
                _write_day(path, {'date': day, 'snapshots': existing})
    return added


def _game_key(g: Dict[str, Any]):
    return (sport_name(g.get('sport')), str(g.get('source_event') or
            f"{g.get('away')}|{g.get('home')}|{g.get('start_utc')}"))


def latest_games(history: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    latest: Dict[Any, Dict[str, Any]] = {}
    for snap in history:
        for g in snap.get('games') or []:
            if not isinstance(g, dict):
                continue
            t, start = parse_time(g.get('captured_at_utc')), parse_time(g.get('start_utc'))
            if not t or not start or t >= start:
                continue
            k = _game_key(g)
            prev = latest.get(k)
            if prev is None or t >= parse_time(prev['captured_at_utc']):
                latest[k] = g
    return list(latest.values())


def _team_score(a: Any, b: Any, sport: str) -> int:
    x, y = ss.norm_team(a), ss.norm_team(b)
    if sport in ('cbb', 'cfb'):
        aliases = {
            'louisiana monroe': 'ul monroe',
            'miami fl': 'miami',
            'miami florida': 'miami',
            'pitt': 'pittsburgh',
        }
        for key, value in aliases.items():
            if x == key or x.startswith(key + ' '):
                x = value + x[len(key):]
                break
        for key, value in aliases.items():
            if y == key or y.startswith(key + ' '):
                y = value + y[len(key):]
                break
    if not x or not y:
        return 0
    if x == y:
        return 3
    if sport in ('nba', 'nfl', 'nhl'):
        return 2 if x.endswith(' ' + y) or y.endswith(' ' + x) else 0
    short, long = (x, y) if len(x) <= len(y) else (y, x)
    if long.startswith(short + ' '):
        rest = long[len(short) + 1:].split()[0]
        if rest in ('state', 'tech', 'international', 'christian'):
            return 0
        return 2
    if ss._team_match(x, y):
        return 1
    return 0


def find_game(sport: str, away: str, home: str, start: Optional[datetime],
              games: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    sport = sport_name(sport)
    if not start:
        return None
    candidates = []
    for g in games:
        if sport_name(g.get('sport')) != sport:
            continue
        gt = parse_time(g.get('start_utc'))
        if not gt or abs((gt - start).total_seconds()) > 6 * 3600:
            continue
        a, h = _team_score(g.get('away'), away, sport), _team_score(g.get('home'), home, sport)
        score = a + h if a and h else 0
        if not score:
            a, h = _team_score(g.get('away'), home, sport), _team_score(g.get('home'), away, sport)
            score = a + h if a and h else 0
        if score:
            candidates.append((score, g))
    if not candidates:
        return None
    candidates.sort(key=lambda c: -c[0])
    if len(candidates) > 1 and candidates[0][0] == candidates[1][0]:
        return None
    return candidates[0][1]


def evaluate(pick: Any, g: Optional[Dict[str, Any]], now: Optional[datetime] = None) -> str:
    now = now or now_utc()
    side = pick_side(pick)
    if not side or not g or not g.get('available'):
        return 'No signal'
    captured, start = parse_time(g.get('captured_at_utc')), parse_time(g.get('start_utc'))
    if not captured or not start or captured >= start or captured > now + timedelta(minutes=5):
        return 'No signal'
    reference = min(now, start)
    if reference - captured > MAX_AGE:
        return 'No signal'
    if not (_pair(g.get('over_bets'), g.get('under_bets')) and _pair(g.get('over_money'), g.get('under_money'))):
        return 'No signal'
    z = side.lower()
    other = 'under' if z == 'over' else 'over'
    ours = float(g[z + '_money']) - float(g[z + '_bets'])
    theirs = float(g[other + '_money']) - float(g[other + '_bets'])
    if ours > 0 and ours > theirs:
        return 'Sharp agrees'
    if theirs > 0 and theirs > ours:
        return 'Sharp against'
    return 'No signal'


def read_picks(day: Optional[str] = None, daily: Optional[Path] = None) -> List[Dict[str, str]]:
    directory = Path(daily or os.environ.get('QISO_DAILY_DIR') or ROOT / 'reports/daily') / 'picks'
    if day:
        path = directory / f'picks-{day}.csv'
    else:
        files = sorted(p for p in directory.glob('picks-????-??-??.csv'))
        if not files:
            return []
        path = files[-1]
    try:
        with path.open(newline='', encoding='utf-8-sig') as f:
            return list(csv.DictReader(f))
    except OSError:
        return []


def _pg_url() -> Optional[str]:
    # Only the hosted Render service writes to the shared database.
    if not os.environ.get('RENDER'):
        return None
    url = (os.environ.get('DATABASE_URL') or '').strip()
    return url if url.startswith(('postgres://', 'postgresql://')) else None


def _pg_connect(url: str):
    import psycopg2
    conn = psycopg2.connect(url, connect_timeout=3, options='-c statement_timeout=5000')
    return conn


def sync_postgres(directory: Optional[Path] = None) -> str:
    """Merge dedicated Sharp Totals history with Postgres so Render restarts retain it."""
    url = _pg_url()
    if not url:
        return 'disabled'
    directory = Path(directory or store_dir())
    conn = None
    try:
        conn = _pg_connect(url)
        with conn:
            with conn.cursor() as cur:
                cur.execute("""CREATE TABLE IF NOT EXISTS sharp_totals_snapshots (
                    id TEXT PRIMARY KEY, day TEXT NOT NULL, captured_at TEXT NOT NULL, payload TEXT NOT NULL)""")
                cur.execute('SELECT id FROM sharp_totals_snapshots')
                remote_ids = {r[0] for r in cur.fetchall()}
                local = load_history(directory)
                local_ids = {s.get('id') for s in local}
                missing = sorted(remote_ids - local_ids)
                restored = []
                for i in range(0, len(missing), 200):
                    cur.execute('SELECT payload FROM sharp_totals_snapshots WHERE id = ANY(%s)',
                                (missing[i:i + 200],))
                    restored.extend(json.loads(r[0]) for r in cur.fetchall())
                for s in local:
                    if s.get('id') not in remote_ids:
                        t = parse_time(s.get('captured_at_utc'))
                        if t:
                            cur.execute(
                                'INSERT INTO sharp_totals_snapshots (id, day, captured_at, payload) '
                                'VALUES (%s, %s, %s, %s) ON CONFLICT (id) DO NOTHING',
                                (s['id'], t.astimezone(PT).date().isoformat(), s['captured_at_utc'],
                                 json.dumps(s, ensure_ascii=False)))
        merge_snapshots(restored, directory)
        return 'ok'
    except Exception as exc:
        # Do not print exception text: database errors can contain connection details.
        return f'failed: {type(exc).__name__}'
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def sync_live(directory: Optional[Path] = None, fetch=None) -> str:
    """Merge recent history captured by the live site into the local daily history."""
    directory = Path(directory or store_dir())
    try:
        since = (now_utc().astimezone(PT).date() - timedelta(days=7)).isoformat()
        url = LIVE_HISTORY_URL + '&since=' + since
        if fetch:
            data = fetch(url)
        else:
            req = Request(url, headers={'User-Agent': 'qiso-sharp-totals', 'Accept': 'application/json'})
            with urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
                data = json.loads(resp.read(30_000_000).decode('utf-8'))
        snaps = data.get('snapshots')
        if not isinstance(snaps, list):
            raise ValueError('invalid history response')
        return f'ok ({merge_snapshots(snaps, directory)} added)'
    except Exception as exc:
        return f'failed: {type(exc).__name__}'


def capture(directory: Optional[Path] = None, fetch=None, picks: Optional[List[Dict[str, str]]] = None) -> Dict[str, Any]:
    directory = Path(directory or store_dir())
    games, status = fetch_current(fetch=fetch)
    try:
        picks = read_picks() if picks is None else picks
        for p in picks:
            g = find_game(p.get('sport', ''), p.get('away', ''), p.get('home', ''),
                          local_start(p.get('start_pt')), games)
            if g is not None:
                g['qiso_event_id'] = str(p.get('event_id') or '')
                g['qiso_pick'] = str(p.get('over_under_pick') or '')
                g['qiso_total'] = str(p.get('market_total') or '')
                g['badge'] = evaluate(g['qiso_pick'], g)
    except Exception:
        pass
    snap = {
        'id': uuid.uuid4().hex,
        'captured_at_utc': now_utc().isoformat(),
        'source': ss.SOURCE_NAME,
        'source_urls': {s: ss.source_url(s) for s in ss.LEAGUE_PATHS},
        'status': status,
        'games': games,
    }
    merge_snapshots([snap], directory)
    return snap


def _pct(v: Any) -> str:
    return f'{float(v):g}%'


def badge_html(pick: Any, g: Optional[Dict[str, Any]], now: Optional[datetime] = None) -> str:
    now = now or now_utc()
    badge = evaluate(pick, g, now)
    cls = {'Sharp agrees': 'st-agrees', 'Sharp against': 'st-against'}.get(badge, 'st-none')
    title = ('Display only; does not change the QISO pick. Sharp side = money percentage higher than '
             'percentage of bets. Source: ScoresAndOdds.')
    out = (f'<div class="sharp-totals" data-sharp-totals="{html.escape(badge, quote=True)}">'
           f'<span class="sharp-totals-label">Sharp Totals</span> '
           f'<span class="sharp-totals-badge {cls}" title="{html.escape(title, quote=True)}">{badge}</span>')
    if g and g.get('available'):
        t = parse_time(g.get('captured_at_utc'))
        start = parse_time(g.get('start_utc'))
        when = t.astimezone(PT).strftime('%b %-d %-I:%M %p PT') if t else ''
        if start and now >= start:
            when += ' (pregame)'
        elif t and now - t > MAX_AGE:
            when += ' (stale)'
        line = f" {float(g['line']):g}" if g.get('line') is not None else ''
        out += (
            f'<div class="sharp-totals-detail">Over{html.escape(line)}: {_pct(g["over_bets"])} bets / '
            f'{_pct(g["over_money"])} money<br>Under{html.escape(line)}: {_pct(g["under_bets"])} bets / '
            f'{_pct(g["under_money"])} money</div>'
            f'<div class="sharp-totals-detail">ScoresAndOdds · {html.escape(when)}</div>'
        )
    return out + '</div>'


CSS = """<style id="sharp-totals-css">
.sharp-totals{margin-top:6px;min-width:150px;white-space:normal;font-size:.72rem;line-height:1.35}
.sharp-totals-label{font-weight:700}
.sharp-totals-badge{display:inline-block;padding:2px 7px;border:1px solid currentColor;border-radius:999px;font-weight:700}
.sharp-totals-badge.st-agrees{color:#5ee08a}
.sharp-totals-badge.st-against{color:#ff8a80}
.sharp-totals-badge.st-none{color:inherit;opacity:.8}
html[data-theme="light"] .sharp-totals-badge.st-agrees{color:#18743a}
html[data-theme="light"] .sharp-totals-badge.st-against{color:#b3261e}
.sharp-totals-detail{margin-top:2px;opacity:.85}
</style>"""

_ROW = re.compile(r'<tr\b[^>]*\bdata-league="([^"]+)"[^>]*>.*?</tr>', re.S)
_CELL = re.compile(r'<td\b[^>]*>(.*?)</td>', re.S)


def _text(s: str) -> str:
    return html.unescape(re.sub(r'<[^>]+>', '', s or '')).strip()


def inject_daily(doc: str, directory: Optional[Path] = None, daily: Optional[Path] = None,
                 now: Optional[datetime] = None) -> str:
    if 'id="sharp-totals-css"' in doc:
        return doc
    now = now or now_utc()
    m = re.search(r'Slate date:\s*(\d{4}-\d{2}-\d{2})', doc)
    day = m.group(1) if m else None
    picks = read_picks(day, daily)
    index = {}
    for p in picks:
        index[(sport_name(p.get('sport')), p.get('away', ''), p.get('home', ''))] = p
    since = None
    if day:
        try:
            since = (datetime.fromisoformat(day).date() - timedelta(days=14)).isoformat()
        except ValueError:
            pass
    games = latest_games(load_history(directory, since=since))
    by_sport: Dict[str, List[Dict[str, Any]]] = {}
    for g in games:
        by_sport.setdefault(sport_name(g.get('sport')), []).append(g)
    count = 0

    def row(mm: re.Match) -> str:
        nonlocal count
        r = mm.group(0)
        cells = list(_CELL.finditer(r))
        if len(cells) != 9:
            return r
        sport = sport_name(html.unescape(mm.group(1)))
        game_html = re.sub(r'<span\b.*?</span>', '', cells[1].group(1), flags=re.S)
        game = _text(game_html)
        if ' @ ' not in game:
            return r
        away, home = game.split(' @ ', 1)
        p = index.get((sport, away, home))
        if p is None:
            # Preserve every game row even if its CSV record cannot be found.
            g = None
            pick = pick_side(_text(cells[5].group(1)))
        else:
            pick = pick_side(_text(cells[5].group(1)))
            g = find_game(sport, away, home, local_start(p.get('start_pt')), by_sport.get(sport, []))
        addition = badge_html(pick, g, now)
        pos = cells[5].end(1)
        count += 1
        return r[:pos] + addition + r[pos:]

    result = _ROW.sub(row, doc)
    if not count:
        return doc
    if '</head>' in result:
        return result.replace('</head>', CSS + '</head>', 1)
    return CSS + result


def start_background(directory: Optional[Path] = None):
    """Keep hosted data current; runs independently of existing refresh jobs."""
    def loop():
        time.sleep(10)
        try:
            sync_postgres(directory)
        except Exception:
            pass
        while True:
            try:
                capture(directory)
                result = sync_postgres(directory)
                if result.startswith('failed'):
                    print('Sharp Totals persistence: ' + result, flush=True)
            except Exception as exc:
                print(f'Sharp Totals capture failed: {type(exc).__name__}', flush=True)
            time.sleep(WEB_REFRESH_SECONDS)
    t = threading.Thread(target=loop, daemon=True, name='qiso-sharp-totals')
    t.start()
    return t


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--sync-live', action='store_true', help='merge recent history from the live website')
    args = ap.parse_args(argv)
    out: Dict[str, Any] = {}
    try:
        if args.sync_live and not os.environ.get('RENDER'):
            out['live_sync'] = sync_live()
        snap = capture()
        out.update(captured_at_utc=snap['captured_at_utc'], games=len(snap['games']), status=snap['status'])
        if _pg_url():
            out['postgres'] = sync_postgres()
    except Exception as exc:
        out['error'] = f'{type(exc).__name__}: {exc}'
    print(json.dumps(out, ensure_ascii=False))
    # Optional display/logging step must never stop the daily forecast pipeline.
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

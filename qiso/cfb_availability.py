"""NB-49: fresh college-football availability from the public KOOGA bowl opt-out tracker.

ESPN's league injury endpoint for college football
(site.api.espn.com/apis/site/v2/sports/football/college-football/injuries) still answers HTTP 200,
but its body only carries a handful of leftover rows dated 2020-2022, so QISO correctly marked the
CFB feed stale and every CFB game UNAVAILABLE. The ESPN CFB game summary has no injuries section
either.

KOOGA's public tracker (https://www.koogaprops.com/college-football/bowl-opt-outs) lists every player
reported out of, or questionable for, an upcoming bowl / CFP game (injuries, NFL opt-outs, transfer
portal departures, suspensions), with a schema.org dateModified. This module fetches and parses it
into the same CSV schema the ESPN injury feeds use, plus a 'source' column.

Freshness: the tracker is used only when its dateModified is at most MAX_AGE_DAYS (2) days old.
Sources, in priority order: data/live/injuries/cfb_kooga.csv (written by the background refresh),
a live fetch (cached in memory + best-effort on disk), and the committed snapshot
data/cfb_availability/cfb_kooga.csv (data/live/ is gitignored, so a fresh Render deploy has no
live cache until the first refresh).

Research & tracking only - not betting advice.
"""
from __future__ import annotations

import html as _html
import io
import json
import os
import re
import tempfile
import threading
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.request import Request, urlopen

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
KOOGA_URL = 'https://www.koogaprops.com/college-football/bowl-opt-outs'
SOURCE_LABEL = 'KOOGA bowl opt-out tracker'
LIVE_CACHE = ROOT / 'data' / 'live' / 'injuries' / 'cfb_kooga.csv'
SNAPSHOT = ROOT / 'data' / 'cfb_availability' / 'cfb_kooga.csv'
MAX_AGE_DAYS = 2
REFETCH_MINUTES = 45
FETCH_TIMEOUT = 8
QUALIFIER_WORDS = {'state', 'tech', 'am', 'oh', 'ohio', 'atlantic', 'international', 'southern'}
USER_AGENT = 'QISO-Research/12 (college football availability; +https://qiso-forecasting.onrender.com)'

COLUMNS = ['sport', 'team_id', 'team', 'player', 'position', 'status', 'out', 'questionable',
           'key_position', 'updated', 'note', 'source']

# Reason -> ESPN-style status. Transfer-portal departures count as out because KOOGA lists a portal
# entrant as missing only when a report says he will not play (undecided ones are labelled separately).
OUT_REASONS = ('injured', 'opted out', 'out', 'suspended', 'left the team', 'not on the bowl roster',
               'transfer portal')
DOUBTFUL_REASONS = ('doubtful',)
QUESTIONABLE_REASONS = ('questionable', 'expected to opt out', 'transfer portal, undecided',
                        'first-half suspension')


def reason_to_status(reason: str) -> str:
    r = re.sub(r'\s+', ' ', (reason or '').strip().lower())
    if r in QUESTIONABLE_REASONS:
        return 'Questionable'
    if r in DOUBTFUL_REASONS:
        return 'Doubtful'
    if r in OUT_REASONS:
        return 'Out'
    if 'undecided' in r or 'questionable' in r or 'expected' in r:
        return 'Questionable'
    if 'doubtful' in r:
        return 'Doubtful'
    return 'Out'


def _text(s: str) -> str:
    return re.sub(r'\s+', ' ', _html.unescape(re.sub(r'<[^>]+>', '', s or ''))).strip()


def parse_date_modified(page: str) -> Optional[str]:
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page or '', re.S):
        d = re.search(r'"dateModified"\s*:\s*"(\d{4}-\d{2}-\d{2})', m.group(1))
        if d:
            return d.group(1)
    d = re.search(r'"dateModified"\s*:\s*"(\d{4}-\d{2}-\d{2})', page or '')
    return d.group(1) if d else None


def parse_tracker(page: str) -> Dict[str, Any]:
    """Parse the KOOGA bowl opt-out tracker HTML into injury rows (ESPN CSV schema + source)."""
    modified = parse_date_modified(page)
    updated = f'{modified}T12:00Z' if modified else ''
    rows: List[Dict[str, Any]] = []
    games: List[Dict[str, Any]] = []
    blocks = re.split(r"<div class='bo-game[^']*'>", page or '')[1:]
    for block in blocks:
        head = re.search(r"<div class='bo-h'>(.*?)</div>", block, re.S)
        game, when = '', ''
        if head:
            w = re.search(r"<span class='tiny'>(.*?)</span>", head.group(1), re.S)
            when = _text(w.group(1)) if w else ''
            b = re.search(r"<b>(.*?)</b>", head.group(1), re.S)
            game = _text(b.group(1)) if b else _text(head.group(1))
        teams = []
        parts = re.split(r"<div class='bo-team'>", block)[1:]
        for part in parts:
            tm = re.match(r"\s*<b>(.*?)</b>", part, re.S)
            if not tm:
                continue
            team = _text(tm.group(1))
            teams.append(team)
            for p in re.finditer(r"<span class='bo-p'[^>]*>\s*<b>(.*?)</b>\s*<span class='tiny'>\((.*?)\)</span>",
                                 part, re.S):
                player = _text(p.group(1))
                detail = _text(p.group(2))
                if not player:
                    continue
                if ',' in detail:
                    pos, reason = [x.strip() for x in detail.split(',', 1)]
                else:
                    pos, reason = '', detail.strip()
                status = reason_to_status(reason)
                rows.append({
                    'sport': 'cfb', 'team_id': '', 'team': team, 'player': player,
                    'position': pos.upper(), 'status': status,
                    'out': status == 'Out', 'questionable': status == 'Questionable',
                    'key_position': pos.upper() == 'QB', 'updated': updated,
                    'note': f'{reason} ({game}{", " + when if when else ""})'.strip(),
                    'source': SOURCE_LABEL,
                })
        games.append({'game': game, 'when': when, 'teams': teams})
    return {'date_modified': modified, 'rows': rows, 'games': games}


def fetch_tracker_html(timeout: int = FETCH_TIMEOUT) -> str:
    req = Request(KOOGA_URL, headers={'User-Agent': USER_AGENT, 'Accept': 'text/html'})
    with urlopen(req, timeout=timeout) as resp:  # noqa: S310 - public page
        return resp.read().decode('utf-8', errors='replace')


def rows_to_frame(rows: List[Dict[str, Any]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=COLUMNS)


def frame_to_csv(df: pd.DataFrame) -> str:
    buf = io.StringIO()
    df.reindex(columns=COLUMNS).to_csv(buf, index=False)
    return buf.getvalue()


def write_csv(df: pd.DataFrame, path: Path) -> bool:
    try:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + '.tmp')
        tmp.write_text(frame_to_csv(df), encoding='utf-8')
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            alt = Path(tempfile.gettempdir()) / 'qiso_cfb_kooga.csv'
            alt.write_text(frame_to_csv(df), encoding='utf-8')
        except OSError:
            pass
        return False


def feed_date(df: Optional[pd.DataFrame]) -> Optional[date]:
    if df is None or df.empty or 'updated' not in df.columns:
        return None
    upd = pd.to_datetime(df['updated'], utc=True, errors='coerce')
    newest = upd.max()
    if pd.isna(newest):
        return None
    return newest.date()


def is_fresh(df: Optional[pd.DataFrame], now: Optional[datetime] = None, max_age_days: int = MAX_AGE_DAYS) -> bool:
    d = feed_date(df)
    if d is None:
        return False
    today = (now or datetime.now(timezone.utc)).date()
    return (today - d).days <= max_age_days


def _read_csv(path: Path) -> Optional[pd.DataFrame]:
    try:
        if not Path(path).exists():
            return None
        df = pd.read_csv(path, dtype={'team_id': str}, keep_default_na=False)
        return df if not df.empty else None
    except Exception:
        return None


def _offline() -> bool:
    return os.environ.get('QISO_OFFLINE', '').lower() in ('1', 'true', 'on')


_MEM: Dict[str, Any] = {'df': None, 'at': 0.0, 'tried': 0.0}
_LOCK = threading.Lock()


def refresh_kooga(inj_dir: Optional[Path] = None, fetch=None, timeout: int = FETCH_TIMEOUT) -> Tuple[Optional[pd.DataFrame], str]:
    """Fetch + parse the tracker and cache it to <inj_dir>/cfb_kooga.csv. Never raises."""
    if _offline() and fetch is None:
        return None, 'offline'
    try:
        page = fetch() if fetch is not None else fetch_tracker_html(timeout)
        parsed = parse_tracker(page)
    except Exception as exc:
        return None, f'KOOGA fetch failed: {type(exc).__name__}'
    if not parsed['rows'] or not parsed['date_modified']:
        return None, 'KOOGA tracker parse returned no rows'
    df = rows_to_frame(parsed['rows'])
    target = (Path(inj_dir) / 'cfb_kooga.csv') if inj_dir is not None else LIVE_CACHE
    write_csv(df, target)
    with _LOCK:
        _MEM['df'], _MEM['at'] = df, time.time()
    return df, 'ok'


def _is_default_dir(inj_dir: Optional[Path]) -> bool:
    if inj_dir is None:
        return True
    try:
        return Path(inj_dir).resolve() == LIVE_CACHE.parent.resolve()
    except OSError:
        return False


def load_cfb_fallback(inj_dir: Optional[Path] = None, allow_fetch: bool = True,
                      now: Optional[datetime] = None) -> Tuple[Optional[pd.DataFrame], str, Optional[datetime]]:
    """Best fresh KOOGA CFB availability frame.

    Returns (df, note, refreshed_at). df is None when no fresh (<= MAX_AGE_DAYS) KOOGA data exists.
    inj_dir: directory holding cfb_kooga.csv (defaults to data/live/injuries). A non-default inj_dir
    (tests) never triggers network access and never reads the committed snapshot.
    """
    default = _is_default_dir(inj_dir)
    cache = (Path(inj_dir) / 'cfb_kooga.csv') if inj_dir is not None else LIVE_CACHE
    candidates: List[Tuple[str, Optional[pd.DataFrame], Optional[datetime]]] = []
    cached = _read_csv(cache)
    if cached is not None:
        candidates.append(('cache', cached, datetime.fromtimestamp(cache.stat().st_mtime, tz=timezone.utc)))
    with _LOCK:
        mem = _MEM['df']
        mem_at = _MEM['at']
    if default and mem is not None:
        candidates.append(('memory', mem, datetime.fromtimestamp(mem_at, tz=timezone.utc)))
    if default:
        snap = _read_csv(SNAPSHOT)
        if snap is not None:
            candidates.append(('snapshot', snap, None))

    fresh = [c for c in candidates if is_fresh(c[1], now)]
    cache_age_min = None
    if cached is not None:
        cache_age_min = (time.time() - cache.stat().st_mtime) / 60.0
    elif default and mem is not None:
        cache_age_min = (time.time() - mem_at) / 60.0

    need_fetch = allow_fetch and default and not _offline() and (not fresh or cache_age_min is None
                                                                  or cache_age_min > REFETCH_MINUTES)
    if need_fetch:
        with _LOCK:
            recently_tried = (time.time() - _MEM['tried']) < 600 and not fresh
            if not recently_tried:
                _MEM['tried'] = time.time()
        if not recently_tried:
            df, note = refresh_kooga(cache.parent)
            if df is not None and is_fresh(df, now):
                return df, 'ok', datetime.now(timezone.utc)
            if df is not None:
                fresh = []  # live page itself is stale: do not fall back to an older copy silently
                candidates.append(('live', df, None))
    if fresh:
        # newest tracker date wins; ties prefer the live cache
        fresh.sort(key=lambda c: (feed_date(c[1]) or date.min, c[0] == 'cache'), reverse=True)
        label, df, mt = fresh[0]
        if mt is None:
            d = feed_date(df)
            mt = datetime(d.year, d.month, d.day, 12, 0, tzinfo=timezone.utc) if d else None
        return df, 'ok', mt
    if candidates:
        return None, f'{SOURCE_LABEL} stale (older than {MAX_AGE_DAYS} days)', None
    return None, f'{SOURCE_LABEL} not available', None


def norm_team(v: Any) -> str:
    import unicodedata
    s = unicodedata.normalize('NFKD', str(v or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]', '', s)


def match_team(feed: pd.DataFrame, team_name: Any) -> Optional[str]:
    """KOOGA team label matching a full team name by normalized prefix ('Pittsburgh' -> 'Pittsburgh Panthers').

    Longest matching label wins, and the label must end on a word boundary of the full name so
    'Miami' does not swallow 'Miamisburg' style names. Exact normalized equality also matches.
    """
    if feed is None or 'team' not in feed.columns:
        return None
    full = str(team_name or '')
    nf = norm_team(full)
    if not nf:
        return None
    words = [norm_team(w) for w in full.split()]
    words = [w for w in words if w]
    prefixes = set()
    acc = ''
    for i, w in enumerate(words):
        acc += w
        # 'Virginia' must not claim 'Virginia Tech Hokies', 'Miami' must not claim 'Miami (OH) ...':
        # a school label may only end where the next word is not a school-name qualifier.
        nxt = words[i + 1] if i + 1 < len(words) else ''
        if nxt in QUALIFIER_WORDS:
            continue
        prefixes.add(acc)
    best = None
    for label in sorted({str(t) for t in feed['team'].dropna()}):
        nl = norm_team(label)
        if not nl:
            continue
        if nl == nf or nl in prefixes:
            if best is None or len(nl) > len(norm_team(best)):
                best = label
    return best


def team_listed(feed: pd.DataFrame, team_name: Any) -> bool:
    return match_team(feed, team_name) is not None


def team_rows(feed: pd.DataFrame, team_name: Any) -> List[Dict[str, Any]]:
    label = match_team(feed, team_name)
    if label is None:
        return []
    return feed[feed['team'].astype(str) == label].to_dict('records')


if __name__ == '__main__':
    df, note = refresh_kooga()
    print(json.dumps({'note': note, 'rows': 0 if df is None else len(df),
                      'date': None if df is None else str(feed_date(df))}))

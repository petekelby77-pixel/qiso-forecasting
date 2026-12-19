"""Build the public research dataset of settled QISO picks.

Reads (read-only):
  * data/ledger/prospective.db          - prospective ledger (settled winner forecasts)
  * data/ledger/snapshots/*.json        - saved ESPN scoreboards (team names + final scores)
  * <daily picks dir>/picks-*.csv       - daily winner + totals picks with High/Med/Low labels
  * dataset/sources/notion_qiso_runs.json - snapshot of the Notion "QISO Runs" database

Writes:
  dataset/qiso_track_record.csv
  dataset/export_summary.json (counts used by dataset/README.md)

Private fields (reasons, notes, bankroll, stakes, Notion URLs) are never copied.
"""
import argparse, csv, glob, json, re, sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
PT = ZoneInfo('America/Los_Angeles')
COLUMNS = ['record_id', 'pregame_timestamp', 'game_date', 'sport', 'game', 'pick_type', 'pick',
           'confidence_label', 'tier_abc', 'model_projection', 'market_line', 'final_score', 'result',
           'source', 'model_version']
SPORT = {'NCAAB': 'CBB', 'cbb': 'CBB', 'ncaab': 'CBB', 'nfl': 'NFL', 'cfb': 'CFB', 'nba': 'NBA',
         'nhl': 'NHL', 'soccer': 'SOCCER', 'SOCCER': 'SOCCER'}
SNAP_SPORT = {'nfl': 'NFL', 'cfb': 'CFB', 'cbb': 'NCAAB', 'nba': 'NBA', 'nhl': 'NHL', 'soccer': 'soccer'}
CONF = {'High': 'High', 'Med': 'Medium', 'Medium': 'Medium', 'Low': 'Low'}

# Daily picks: the time the lines were pulled (Pacific), as written on each day's Notion page /
# line_source note. This is an asserted time, not a ledger-verified timestamp.
DAILY_LINE_PULL_PT = {
    '2026-11-28': '02:00', '2026-12-05': '09:10', '2026-12-06': '09:10', '2026-12-07': '09:04',
    '2026-12-08': '09:14', '2026-12-10': '09:04', '2026-12-11': '09:10', '2026-12-12': '09:15',
    '2026-12-13': '09:05', '2026-12-14': '09:10', '2026-12-15': '09:13', '2026-12-16': '09:05',
    '2026-12-17': '09:13', '2026-12-18': '09:03', '2026-12-19': '09:05',
}


def iso_utc(value):
    t = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def pt_date(value):
    return datetime.fromisoformat(str(value).replace('Z', '+00:00')).astimezone(PT).date().isoformat()


def num(x, places=4):
    if x is None or x == '':
        return ''
    return f'{round(float(x), places):g}' if places >= 4 else f'{round(float(x), places)}'


def norm(s):
    return re.sub(r'[^a-z0-9]', '', str(s).lower())


def load_snapshots(snap_dir):
    """{(ledger sport, event_id): game info} from saved ESPN scoreboards, plus abbreviation map."""
    games, abbr = {}, {}
    for p in sorted(glob.glob(str(Path(snap_dir) / '*.json'))):
        meta = json.loads(Path(p).read_text())
        sport = SNAP_SPORT.get(meta.get('sport'))
        if sport is None:
            continue
        for e in meta.get('payload', {}).get('events', []):
            for c in e.get('competitions', [{}])[0].get('competitors', []):
                t = c.get('team', {})
                if t.get('abbreviation') and t.get('displayName'):
                    abbr[(meta['sport'], t['abbreviation'])] = t['displayName']
            status = e.get('competitions', [{}])[0].get('status', {}).get('type', {})
            comps = {c.get('homeAway'): c for c in e.get('competitions', [{}])[0].get('competitors', [])}
            if 'home' not in comps or 'away' not in comps:
                continue
            g = games.setdefault((sport, str(e['id'])), {
                'away': comps['away']['team'].get('displayName'), 'home': comps['home']['team'].get('displayName'),
                'start': e.get('date'), 'neutral': bool(e.get('competitions', [{}])[0].get('neutralSite'))})
            if status.get('completed'):
                try:
                    g['score'] = (int(float(comps['away']['score'])), int(float(comps['home']['score'])))
                except (KeyError, TypeError, ValueError):
                    pass
    return games, abbr


def ledger_rows(db, games):
    con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
    try:
        rows = con.execute('SELECT f.sport, f.event, f.version, f.generated, f.start, f.p, f.baseline, s.outcome '
                           'FROM settlements s JOIN forecasts f ON f.sport=s.sport AND f.event=s.event '
                           'ORDER BY f.start, f.sport, f.event').fetchall()
    finally:
        con.close()
    out, settled_events = [], set()
    for sport, event, version, generated, start, p, baseline, outcome in rows:
        g = games.get((sport, str(event)))
        if g is None or 'score' not in g:
            raise SystemExit(f'No saved final score for ledger event {sport} {event}')
        if not datetime.fromisoformat(generated) < datetime.fromisoformat(start):
            raise SystemExit(f'Ledger forecast not pre-game: {sport} {event}')
        p = json.loads(p)
        b = json.loads(baseline) if baseline else None
        i = max(range(3), key=p.__getitem__)
        pick = g['home'] if i == 0 else 'Draw' if i == 1 else g['away']
        a_s, h_s = g['score']
        actual = 0 if h_s > a_s else 2 if h_s < a_s else 1
        if actual != outcome:
            raise SystemExit(f'Saved score disagrees with ledger outcome for {sport} {event}')
        sp = SPORT.get(sport, sport)
        settled_events.add((sp, str(event)))
        out.append({
            'record_id': f'PL-{sp}-{event}-winner', 'pregame_timestamp': iso_utc(generated),
            'game_date': pt_date(start), 'sport': sp, 'game': f"{g['away']} @ {g['home']}",
            'pick_type': 'winner', 'pick': 'Draw' if i == 1 else f'{pick} win',
            'confidence_label': '', 'tier_abc': '', 'model_projection': num(p[i]),
            'market_line': num(b[i]) if b else '', 'final_score': f'{a_s}-{h_s}',
            'result': 'win' if i == outcome else 'loss', 'source': 'prospective_ledger',
            'model_version': 'candidate (prospective freeze)', '_event': (sp, str(event)),
        })
    return out, settled_events


def split_game(game):
    gm = re.sub(r'\(.*?\)', '', game)
    gm = re.sub(r'#\d+\s*', '', gm).strip()
    sep = ' @ ' if ' @ ' in gm else ' vs '
    a, h = [x.strip() for x in gm.split(sep)]
    return a, h, sep


def pick_side(pwn, a, h):
    """Which listed team a pick names; exact match wins over prefix (Georgia vs Georgia Tech)."""
    na, nh = norm(a), norm(h)
    if (pwn == na) != (pwn == nh):
        return pwn == na, pwn == nh
    return (na.startswith(pwn) or pwn in na), (nh.startswith(pwn) or pwn in nh)


def daily_scores(final, a, h, league, abbr):
    """Return (score_of_listed_first_team, score_of_listed_second_team)."""
    fs = re.sub(r'\(total.*?\)', '', final)
    # split into (label, score) pieces: a label is the text before each score.
    # A score is a number not glued to letters, so '76ers' is part of a team name.
    pieces, last = [], 0
    for m in re.finditer(r'(?<![A-Za-z0-9])(\d+)(?![A-Za-z0-9])', fs):
        pieces.append((fs[last:m.start()].strip(' ,-'), int(m.group(1))))
        last = m.end()
    pairs = pieces
    names = {'a': [a], 'b': [h]}
    for side, team in (('a', a), ('b', h)):
        for (sp, ab), full in abbr.items():
            if sp == league.lower() and norm(full).find(norm(team)) >= 0:
                names[side].append(ab)
    got = {}
    unnamed = []
    for name, s in pairs:
        nn = norm(name)
        if not nn:
            unnamed.append(s)
            continue
        hit = None
        cands = [(side, norm(c)) for side in ('a', 'b') for c in names[side]]
        exact = [sd for sd, cn in cands if cn == nn]
        if exact:
            hit = (exact[0], 0)
        else:
            # prefix match, preferring the longest candidate name
            part = [(len(cn), sd) for sd, cn in cands if cn.startswith(nn) or nn.startswith(cn)]
            if part:
                hit = (max(part)[1], 0)
        if hit is None:
            raise ValueError(f'cannot match {name!r} in {final!r} to {a} / {h}')
        got[hit[0]] = s
    if unnamed and len(unnamed) == 1 and len(got) == 1:
        missing = 'b' if 'a' in got else 'a'
        got[missing] = unnamed[0]
    if 'a' not in got or 'b' not in got:
        raise ValueError(f'cannot parse final score {final!r} for {a} / {h}')
    return got['a'], got['b']


def find_event(games, league, date, a, h, sep):
    sp = {'CBB': 'NCAAB'}.get(league, league)
    hits = []
    for (s, eid), g in games.items():
        if s != sp or pt_date(g['start']) != date:
            continue
        ga, gh = norm(g['away']), norm(g['home'])
        if sep == ' @ ':
            ok = (ga.startswith(norm(a)) or norm(a) in ga) and (gh.startswith(norm(h)) or norm(h) in gh)
        else:
            ok = ((ga.startswith(norm(a)) or norm(a) in ga) and (gh.startswith(norm(h)) or norm(h) in gh)) or \
                 ((gh.startswith(norm(a)) or norm(a) in gh) and (ga.startswith(norm(h)) or norm(h) in ga))
        if ok:
            hits.append((eid, g))
    return hits[0] if len(hits) == 1 else (None, None)


def daily_rows(daily_dir, games, abbr):
    out, skipped_unsettled = [], 0
    for f in sorted(glob.glob(str(Path(daily_dir) / 'picks-*.csv'))):
        with open(f, newline='') as fh:
            for n, r in enumerate(csv.DictReader(fh), start=1):
                wr, our = (r.get('winner_result') or '').strip().lower(), (r.get('ou_result') or '').strip().lower()
                if not wr and not our:
                    skipped_unsettled += 1
                    continue
                date, league = r['date'].strip(), r['league'].strip().upper()
                a, h, sep = split_game(r['game'])
                sa, sb = daily_scores(r['final_score'], a, h, league, abbr)
                pull_day = Path(f).stem.replace('picks-', '')
                hhmm = DAILY_LINE_PULL_PT[pull_day]
                ts = iso_utc(datetime.fromisoformat(f'{pull_day}T{hhmm}:00').replace(tzinfo=PT))
                eid, g = find_event(games, league, date, a, h, sep)
                if g is not None and 'score' in g:
                    snap = g['score']
                    if sep == ' @ ' and tuple(snap) != (sa, sb):
                        raise SystemExit(f'Daily score disagrees with ESPN snapshot: {r["game"]} {r["final_score"]}')
                game = f'{a} @ {h}' if sep == ' @ ' else f'{a} vs {h} (neutral site)'
                slug = re.sub(r'[^a-z0-9]+', '-', f'{a} {h}'.lower()).strip('-')
                base = {'pregame_timestamp': ts, 'game_date': date, 'sport': SPORT.get(league, league),
                        'game': game, 'final_score': f'{sa}-{sb}', 'source': 'daily_picks_csv',
                        'model_version': '', 'tier_abc': '', 'model_projection': '',
                        '_event': (SPORT.get(league, league), eid) if eid else None}
                resmap = {'won': 'win', 'lost': 'loss', 'push': 'push', 'win': 'win', 'loss': 'loss'}
                if wr:
                    pw = r['pick_winner'].strip()
                    pwn = norm(pw.replace('(FL)', ''))
                    pick_first, pick_second = pick_side(pwn, a, h)
                    if pick_first == pick_second:
                        raise SystemExit(f'Cannot tell which team was picked: {pw} in {r["game"]}')
                    computed = 'win' if ((sa > sb) if pick_first else (sb > sa)) else 'loss'
                    if sa == sb:
                        computed = 'push'
                    if computed != resmap[wr]:
                        raise SystemExit(f'Recorded winner result disagrees with score: {r["game"]}')
                    spread = re.sub(r'\s*\(.*?\)', '', r.get('spread') or '').strip()
                    out.append(dict(base, record_id=f'DP-{date}-{slug}-winner', pick_type='winner',
                                    pick=f'{pw} win', confidence_label=CONF.get(r['winner_conf'].strip(), r['winner_conf'].strip()),
                                    market_line=f'spread {spread}' if spread else '', result=computed))
                if our:
                    side = r['ou_pick'].strip().split()[0].capitalize()
                    line = float(r['total'])
                    total = sa + sb
                    computed = 'push' if total == line else 'win' if ((total > line) == (side == 'Over')) else 'loss'
                    if computed != resmap[our]:
                        raise SystemExit(f'Recorded O/U result disagrees with score: {r["game"]}')
                    out.append(dict(base, record_id=f'DP-{date}-{slug}-total', pick_type='total',
                                    pick=f'{side} {line:g}', confidence_label=CONF.get(r['ou_conf'].strip(), r['ou_conf'].strip()),
                                    market_line=f'{line:g}', result=computed))
    return out, skipped_unsettled


def notion_rows(path, games, settled_events):
    data = json.loads(Path(path).read_text())['rows']
    out = Counter()
    rows = []
    for r in data:
        title = r.get('Prediction') or ''
        m = re.match(r'^(\w+) (O/U|winner): (.+?) \(', title)
        if not m:
            out['daily_page' if title.startswith('Predictions —') else 'other_non_pick'] += 1
            continue
        sp = SPORT.get(m.group(1), m.group(1))
        kind = 'total' if m.group(2) == 'O/U' else 'winner'
        eid = r.get('espn_event_id')
        ledger_sport = 'NCAAB' if sp == 'CBB' else sp
        g = games.get((ledger_sport, eid))
        if g is None or 'score' not in g:
            out['unsettled'] += 1
            continue
        if kind == 'winner' and (sp, eid) in settled_events:
            out['winner_duplicate_of_ledger_event'] += 1
            continue
        run = r.get('run_time')
        if not run or not datetime.fromisoformat(run.replace('Z', '+00:00')) < datetime.fromisoformat(g['start'].replace('Z', '+00:00')):
            out['not_pregame'] += 1
            continue
        a_s, h_s = g['score']
        text = r.get('Predicted Outcome') or ''
        page = r['page_id']
        row = {'record_id': f'NR-{page}-{kind}', 'pregame_timestamp': iso_utc(run), 'game_date': pt_date(g['start']),
               'sport': sp, 'game': f"{g['away']} @ {g['home']}", 'pick_type': kind,
               'confidence_label': '', 'final_score': f'{a_s}-{h_s}', 'source': 'notion_qiso_runs',
               '_event': (sp, eid)}
        if kind == 'winner':
            pick = m.group(3).strip()
            actual = g['home'] if h_s > a_s else g['away'] if a_s > h_s else 'Draw'
            mv = re.search(r'winner model = (v\d+) score model', text)
            row.update(pick=f'{pick} win', tier_abc='', model_projection=num(r.get('Model Probability')),
                       market_line=num(r.get('Market Probability')), result='win' if pick == actual else 'loss',
                       model_version=f'{mv.group(1)} score model' if mv else '')
        else:
            side, line = m.group(3).split()[0].capitalize(), float(m.group(3).split()[1])
            mt = re.search(r'model total ([\d.]+)', text)
            tier = re.search(r'tier ([ABC])', text)
            tm = re.search(r'totals model (v\d+)', text)
            total = a_s + h_s
            row.update(pick=f'{side} {line:g}', tier_abc=tier.group(1) if tier else '',
                       model_projection=num(mt.group(1), 1) if mt else '', market_line=f'{line:g}',
                       result='push' if total == line else 'win' if ((total > line) == (side == 'Over')) else 'loss',
                       model_version=f'totals {tm.group(1)}' if tm else '')
        rows.append(row)
        out[f'included_{kind}'] += 1
    return rows, dict(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--db', type=Path, default=ROOT / 'data/ledger/prospective.db')
    ap.add_argument('--snapshots', type=Path, default=ROOT / 'data/ledger/snapshots')
    ap.add_argument('--daily-dir', type=Path, default=Path('/workspace/predictions'))
    ap.add_argument('--notion', type=Path, default=ROOT / 'dataset/sources/notion_qiso_runs.json')
    ap.add_argument('--out', type=Path, default=ROOT / 'dataset/qiso_track_record.csv')
    a = ap.parse_args()

    games, abbr = load_snapshots(a.snapshots)
    led, settled = ledger_rows(a.db, games)
    daily, unsettled_daily = daily_rows(a.daily_dir, games, abbr)
    notion, notion_stats = notion_rows(a.notion, games, settled)
    rows = led + daily + notion
    rows.sort(key=lambda r: (r['game_date'], r['pregame_timestamp'], r['sport'], r['game'], r['pick_type'], r['source']))
    ids = [r['record_id'] for r in rows]
    if len(ids) != len(set(ids)):
        raise SystemExit('Duplicate record_id')
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction='ignore', quoting=csv.QUOTE_MINIMAL, lineterminator='\n')
        w.writeheader()
        w.writerows(rows)

    def counts(key, subset=None):
        return dict(sorted(Counter(r[key] or '(blank)' for r in (subset or rows)).items()))

    def record(subset):
        c = Counter(r['result'] for r in subset)
        dec = c['win'] + c['loss']
        return {'win': c['win'], 'loss': c['loss'], 'push': c['push'],
                'win_pct': round(100 * c['win'] / dec, 1) if dec else None}

    # cross-source overlap: same ESPN event + same pick type present from more than one source
    ev = {}
    for r in rows:
        if r.get('_event') and r['_event'][1]:
            ev.setdefault((r['_event'], r['pick_type']), set()).add(r['source'])
    overlap = Counter(' + '.join(sorted(v)) for v in ev.values() if len(v) > 1)
    summary = {
        'rows': len(rows), 'by_source': counts('source'), 'by_sport': counts('sport'),
        'by_pick_type': counts('pick_type'), 'by_result': counts('result'),
        'overall': record(rows),
        'record_by_source': {s: record([r for r in rows if r['source'] == s]) for s in sorted({r['source'] for r in rows})},
        'record_by_sport': {s: record([r for r in rows if r['sport'] == s]) for s in sorted({r['sport'] for r in rows})},
        'record_by_pick_type': {s: record([r for r in rows if r['pick_type'] == s]) for s in sorted({r['pick_type'] for r in rows})},
        'record_by_confidence': {s: record([r for r in rows if (r['confidence_label'] or '(blank)') == s])
                                 for s in sorted({r['confidence_label'] or '(blank)' for r in rows})},
        'source_x_pick_type': dict(sorted(Counter(f"{r['source']} / {r['pick_type']}" for r in rows).items())),
        'source_x_sport': dict(sorted(Counter(f"{r['source']} / {r['sport']}" for r in rows).items())),
        'date_range': [min(r['game_date'] for r in rows), max(r['game_date'] for r in rows)],
        'daily_unsettled_games_skipped': unsettled_daily,
        'notion_stats': notion_stats,
        'same_event_and_pick_type_in_multiple_sources': dict(sorted(overlap.items())),
        'daily_rows_without_event_match': sum(1 for r in daily if not r.get('_event')),
    }
    (a.out.parent / 'export_summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()

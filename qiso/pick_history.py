"""Read-only, server-paginated history of settled picks."""
from __future__ import annotations

import html
import os
import threading
import time
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

from qiso.daily_changes import read_json

ROOT = Path(__file__).resolve().parents[1]
PAGE_SIZE = 50
_CACHE = {}
_LOCK = threading.Lock()
SOURCES = {
    'combined': 'Official record + additional tracked picks',
    'official': 'Official QISO record only',
    'tracker': 'Secondary closing-line tracker only',
}
MARKETS = {'moneyline': 'Moneyline', 'spread': 'Spread', 'total': 'Total'}
RESULTS = {'win': 'Win', 'loss': 'Loss', 'push': 'Push'}


def e(v):
    return html.escape('' if v is None else str(v), quote=True)


def sport(v):
    s = str(v or '').strip().upper()
    return {'NCAAB': 'CBB', 'NCAAF': 'CFB', 'EPL': 'SOCCER'}.get(s, s)


def _normalize(r, source):
    if not isinstance(r, dict):
        return None
    result = str(r.get('result') or '').lower()
    if result not in RESULTS:
        return None
    market = str(r.get('market') or '').lower()
    typ = str(r.get('type') or '').lower()
    if market in ('ml', 'winner', 'straight'):
        market = 'moneyline'
    elif market in ('ou', 'over_under', 'totals'):
        market = 'total'
    elif market in ('ats', 'spreads'):
        market = 'spread'
    elif not market:
        market = {'winner': 'moneyline', 'total': 'total'}.get(typ, typ)
    return {
        'id': str(r.get('id') or ''), 'sport': sport(r.get('sport')),
        'date': str(r.get('date') or '')[:10], 'start': str(r.get('start') or ''),
        'game': str(r.get('game') or ''), 'pick': str(r.get('pick') or ''),
        'market': market, 'result': result, 'source': source,
        'prob': r.get('model_prob', r.get('p')),
    }


def load(root=ROOT):
    root = Path(root)
    paths = [root / 'data/record_ledger.json', root / 'data/clv_summary.json',
             Path(os.environ.get('QISO_LEDGER_PATH') or root / 'data/ledger/prospective.db')]
    sig = [str(root)]
    for p in paths:
        try:
            st = p.stat()
            sig.append((st.st_mtime_ns, st.st_size))
        except OSError:
            sig.append(None)
    signature = tuple(sig)
    with _LOCK:
        hit = _CACHE.get(str(root))
        if hit and hit[0] == signature and time.time() - hit[1] < 300:
            return hit[2]
        official_raw = []
        if root.resolve() == ROOT.resolve():
            try:
                from qiso.record_rebuild import build_ledger_records
                db = Path(os.environ.get('QISO_LEDGER_PATH') or (root / 'data/ledger/prospective.db'))
                if not db.is_absolute():
                    db = root / db
                official_raw = build_ledger_records(db).get('records') or []
            except Exception:
                official_raw = []
        snap = read_json(root / 'data/record_ledger.json')
        snap_rows = snap.get('records') or [] if isinstance(snap, dict) else []
        if not official_raw or len(snap_rows) > len(official_raw):
            official_raw = snap_rows
        official = [x for x in (_normalize(r, 'Official') for r in official_raw) if x]
        tracker_doc = read_json(root / 'data/clv_summary.json')
        tracker_raw = tracker_doc.get('records') or [] if isinstance(tracker_doc, dict) else []
        tracker = []
        for r in tracker_raw:
            if not isinstance(r, dict):
                continue
            src = str(r.get('src') or '')
            label = {'daily': 'Daily tracker', 'notion': 'Notion tracker', 'ledger': 'Closing-line audit'}.get(src, 'Tracker')
            x = _normalize(r, label)
            if x:
                tracker.append(x)
        combined = list(official)
        seen = {(r['sport'], r['id'], r['market']) for r in combined if r['id']}
        for r in tracker:
            k = (r['sport'], r['id'], r['market'])
            if r['id'] and k in seen:
                continue
            combined.append(r)
            if r['id']:
                seen.add(k)
        data = {'combined': combined, 'official': official, 'tracker': tracker}
        for rows in data.values():
            rows.sort(key=lambda r: (r['date'], r['start'], r['id']), reverse=True)
        _CACHE[str(root)] = (signature, time.time(), data)
        return data


def query(params, root=ROOT):
    def get(name):
        v = params.get(name, '')
        if isinstance(v, (list, tuple)):
            v = v[0] if v else ''
        return str(v or '').strip()[:120]

    f = {k: get(k) for k in ('source', 'sport', 'from', 'to', 'market', 'result', 'q')}
    if f['source'] not in SOURCES:
        f['source'] = 'combined'
    f['sport'] = sport(f['sport'])
    errors = []
    for k in ('from', 'to'):
        if f[k]:
            try:
                f[k] = date.fromisoformat(f[k]).isoformat()
            except ValueError:
                errors.append(f'Invalid {"start" if k == "from" else "end"} date ignored.')
                f[k] = ''
    if f['from'] and f['to'] and f['from'] > f['to']:
        errors.append('The start date is after the end date.')
    data = load(root)
    rows = data[f['source']]
    q = f['q'].casefold()
    out = []
    for r in rows:
        if f['sport'] and r['sport'] != f['sport']:
            continue
        if f['from'] and r['date'] < f['from']:
            continue
        if f['to'] and r['date'] > f['to']:
            continue
        if f['market'] and r['market'] != f['market']:
            continue
        if f['result'] and r['result'] != f['result']:
            continue
        if q and q not in r['game'].casefold():
            continue
        out.append(r)
    counts = {k: 0 for k in RESULTS}
    for r in out:
        counts[r['result']] += 1
    decided = counts['win'] + counts['loss']
    pages = max(1, (len(out) + PAGE_SIZE - 1) // PAGE_SIZE)
    try:
        page = int(get('page') or 1)
    except ValueError:
        page = 1
    page = min(max(1, page), pages)
    sports = sorted({r['sport'] for r in rows if r['sport']})
    return {
        'filters': f, 'errors': errors, 'total': len(out), 'counts': counts,
        'hit_rate': round(100.0 * counts['win'] / decided, 1) if decided else None,
        'page': page, 'pages': pages, 'rows': out[(page - 1) * PAGE_SIZE:page * PAGE_SIZE],
        'sports': sports,
    }


def render(params=None, root=ROOT):
    from qiso import tools_pages
    d = query(params or {}, root)
    f = d['filters']

    def select(name, label, options, all_label=None):
        opts = ([] if all_label is None else [('', all_label)]) + list(options)
        body = ''.join(f'<option value="{e(v)}"' + (' selected' if f[name] == v else '') + f'>{e(t)}</option>'
                       for v, t in opts)
        return f'<label>{e(label)}<select name="{name}">{body}</select></label>'

    c = d['counts']
    hit = f'{d["hit_rate"]:.1f}%' if d['hit_rate'] is not None else '—'
    errors = ''.join(f'<p class="qh-loss">{e(x)}</p>' for x in d['errors'])
    cards = []
    for r in d['rows']:
        try:
            prob = f' · {float(r["prob"]):.1%}' if r['prob'] is not None else ''
        except (TypeError, ValueError):
            prob = ''
        cls = {'win': 'qh-win', 'loss': 'qh-loss', 'push': 'qh-push'}[r['result']]
        cards.append(
            f'<article class="qh-row"><div class="qh-meta"><span>{e(r["date"])} · {e(r["sport"])} · '
            f'{e(MARKETS.get(r["market"], r["market"]))}</span><strong class="{cls}">{e(RESULTS[r["result"]])}</strong></div>'
            f'<div class="qh-game">{e(r["game"])}</div>'
            f'<div>{e(r["pick"])}{e(prob)} <span class="qh-muted">· {e(r["source"])}</span></div></article>')

    def link(page, label):
        q = {k: v for k, v in f.items() if v}
        q['page'] = str(page)
        return f'<a class="qh-button" href="/history?{e(urlencode(q))}">{label}</a>'

    pager = ''
    if d['total']:
        start = (d['page'] - 1) * PAGE_SIZE + 1
        end = min(d['total'], d['page'] * PAGE_SIZE)
        pager = ('<div class="qh-pages">' + (link(d['page'] - 1, '← Previous') if d['page'] > 1 else '<span></span>')
                 + f'<span>Page {d["page"]} of {d["pages"]}<br><small>{start:,}–{end:,} of {d["total"]:,}</small></span>'
                 + (link(d['page'] + 1, 'Next →') if d['page'] < d['pages'] else '<span></span>') + '</div>')

    body = f"""<div id="qiso-pick-history">
<h1>Pick History</h1>
<p class="qh-muted">Settled picks, newest first. Research and tracking only, not betting advice.</p>
<form method="get" action="/history" class="qh-filters">
<label class="qh-wide">Team name<input type="search" name="q" value="{e(f['q'])}" placeholder="Search teams" enterkeyhint="search"></label>
{select('sport', 'Sport', [(s, s) for s in d['sports']], 'All sports')}
{select('market', 'Market', MARKETS.items(), 'All markets')}
{select('result', 'Result', RESULTS.items(), 'All results')}
{select('source', 'Source', SOURCES.items())}
<label>From<input type="date" name="from" value="{e(f['from'])}"></label>
<label>To<input type="date" name="to" value="{e(f['to'])}"></label>
<button type="submit">Apply filters</button><a class="qh-button" href="/history">Reset</a>
</form>
{errors}
<div class="qh-summary" id="qiso-history-summary" role="status">
<strong>{c['win'] + c['loss'] + c['push']:,} settled</strong>
<span class="qh-win">{c['win']:,} W</span><span class="qh-loss">{c['loss']:,} L</span>
<span class="qh-push">{c['push']:,} Push</span><strong>Hit rate {hit}</strong>
</div>
<p class="qh-muted">Hit rate = wins ÷ (wins + losses); pushes are excluded. The combined view keeps the official pick when the same game and market appear more than once.</p>
{pager if d['pages'] > 1 else ''}
{''.join(cards) if cards else '<p>No settled picks match these filters.</p>'}
{pager}
<p class="qh-muted"><a href="/history/journal">Previous history view and journal notes</a> · <a href="/record">Official record</a></p>
</div>"""
    css = """<style>
#qiso-pick-history{max-width:900px;margin:auto}
#qiso-pick-history a{color:#7dd3fc}
.qh-filters{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;padding:12px;border:1px solid rgba(212,175,55,.3);border-radius:12px;background:#101214}
.qh-filters label{display:flex;flex-direction:column;gap:4px;min-width:0;font-size:.8rem;color:#cbd5e1}
.qh-filters .qh-wide{grid-column:1/-1}
.qh-filters input,.qh-filters select{width:100%;min-width:0;min-height:46px;padding:8px;border:1px solid #3f4650;border-radius:8px;background:#08090b;color:#fff;font-size:16px;color-scheme:dark}
.qh-filters button,#qiso-pick-history .qh-button{display:flex;align-items:center;justify-content:center;min-height:46px;padding:8px 12px;border:1px solid #59616b;border-radius:8px;font-size:15px;font-weight:600;text-decoration:none;text-align:center;cursor:pointer}
.qh-filters button{background:#166534;border-color:#4ade80;color:white}
.qh-summary{display:flex;flex-wrap:wrap;gap:8px 16px;align-items:center;margin:14px 0 4px;font-size:1.05rem}
.qh-win{color:#4ade80}.qh-loss{color:#f87171}.qh-push{color:#fcd34d}.qh-muted{color:#a1a8b3;font-size:.82rem}
.qh-row{padding:11px 12px;margin:8px 0;border:1px solid #30343a;border-radius:10px;background:repeating-linear-gradient(45deg,rgba(255,255,255,.025) 0 2px,transparent 2px 4px),#101214;font-size:.9rem;overflow-wrap:anywhere}
.qh-meta{display:flex;justify-content:space-between;gap:8px;color:#a1a8b3;font-size:.78rem}
.qh-game{font-weight:650;margin:3px 0;color:#f8fafc}
.qh-pages{display:grid;grid-template-columns:1fr auto 1fr;align-items:center;gap:8px;margin:12px 0;text-align:center;font-size:.85rem}
@media(min-width:700px){.qh-filters{grid-template-columns:repeat(4,minmax(0,1fr))}.qh-filters label:nth-child(5){grid-column:span 1}}
</style>"""
    return tools_pages._shell('Pick History', '/history', body, extra_css=css)

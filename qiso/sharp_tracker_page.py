"""Lightweight mobile page for the Sharp Money Tracker."""
from __future__ import annotations

import html
from pathlib import Path

from qiso.sharp_tracker import (BREAK_EVEN, GAP_THRESHOLD, ROOT, PT, agreement, line_text,
                                now_utc, read_log, side_name, sport, summarize, ts)

TYPES = {'gap': 'Money vs. tickets', 'rlm': 'Reverse line move', 'both': 'Both'}
MARKETS = {'spread': 'Spread', 'total': 'Total', 'moneyline': 'Moneyline'}
AGREE = {'agrees': 'QISO agrees', 'disagrees': 'QISO disagrees', 'none': 'No QISO lean'}


def e(v):
    return html.escape('' if v is None else str(v), quote=True)


def pct(v):
    return '—' if v is None else f'{v:.1f}%'


def n(v):
    try:
        return f'{float(v):g}'
    except (TypeError, ValueError):
        return '—'


def when(v, full=False):
    t = ts(v)
    if not t:
        return '—'
    return t.astimezone(PT).strftime('%b %-d, %-I:%M %p PT' if full else '%-I:%M %p PT')


def price(entry, q):
    if not q:
        return '—'
    v = q.get('line')
    if v is None and entry['market'] == 'moneyline' and q.get('probability') is not None:
        return f"{q['probability']:.1%} no-vig"
    if v is None:
        return '—'
    if entry['market'] in ('spread', 'moneyline'):
        return f'{v:+g}'
    return f'{v:g}'


def record(s):
    return f"{s['win']}–{s['loss']}–{s['push']}"


def table(title, entries, fn, order=None):
    groups = {}
    for x in entries:
        groups.setdefault(fn(x), []).append(x)
    keys = list(order or [])
    keys += sorted(k for k in groups if k not in keys)
    rows = []
    for k in keys:
        if k not in groups and order is None:
            continue
        s = summarize(groups.get(k, []))
        small = f"<small>small sample</small>" if s['graded'] < 30 else ''
        label = str(k).upper() if title == 'By sport' else k
        rows.append(f"<tr><th scope=\"row\">{e(label)}{small}</th>"
                    f"<td>{record(s)}</td><td>{pct(s['hit_rate'])}</td><td>{pct(s['clv_rate'])}</td></tr>")
    if not rows:
        return f'<h3>{e(title)}</h3><p class="muted">No signals recorded yet.</p>'
    return (f'<h3>{e(title)}</h3><table><thead><tr><th scope="col">Segment</th>'
            f'<th scope="col">W–L–P</th><th scope="col">Hit rate</th><th scope="col">Beat close</th>'
            f'</tr></thead><tbody>{"".join(rows)}</tbody></table>')


def card(x, now):
    a = agreement(x)
    q = x.get('qiso') or {}
    cls = {'agrees': 'good', 'disagrees': 'bad'}.get(a, 'muted')
    detail = ''
    if a != 'none':
        detail = f" — {e(q.get('label'))}"
        if x['market'] != 'spread':
            detail += ' (passes QISO rules)' if q.get('qualified') else ' (lean only)'
    flags = q.get('flags') or []
    warnings = [f for f in flags if f != 'no official QISO total play']
    warn = f'<div class="warn">{e("; ".join(warnings))}</div>' if warnings else ''
    start = ts(x['start_utc'])
    started = bool(start and now >= start)
    state = ''
    if x.get('result') in ('win', 'loss', 'push'):
        state = x['result'].capitalize()
    elif started:
        state = 'Started — awaiting result'
    elif not x.get('active', True):
        state = 'Signal no longer present'
    latest = x.get('latest_qiso') or {}
    changed = ''
    if not started and latest and latest.get('agreement') != a:
        changed = (f'<div class="muted">Latest check: {e(AGREE.get(latest.get("agreement"), "No QISO lean"))}'
                   f' — {e(latest.get("label"))}</div>')
    return f"""<article class="signal">
<div class="meta"><span>{e(when(x['start_utc']))} · {e(x['sport'])} · {e(MARKETS.get(x['market'],x['market']))}</span><span>{e(TYPES.get(x['signal_type'],x['signal_type']))}</span></div>
<div class="muted">{e(x['away'])} @ {e(x['home'])}</div>
<strong class="pick">{e(x['label'])}</strong>
<div>{n(x.get('tickets'))}% tickets · {n(x.get('money'))}% money · gap {float(x.get('gap') or 0):+g} pts</div>
<div class="muted">Opener {e(price(x,x.get('opener')))} → at signal {e(price(x,x.get('line')))} · first seen {e(when(x.get('first_seen_utc')))}</div>
<div class="{cls}">{e(AGREE[a])}{detail}</div>{warn}{changed}
{f'<div class="muted">{e(state)}</div>' if state else ''}
</article>"""


def render(root=ROOT, now=None):
    now = now or now_utc()
    log = read_log(Path(root))
    entries = list(log['signals'].values())
    s = summarize(entries)
    today = now.astimezone(PT).date().isoformat()
    todays = sorted((x for x in entries if x.get('date') == today),
                    key=lambda x: (x.get('start_utc') or '', x.get('sport') or '', x.get('label') or ''))
    live = [x for x in todays if x.get('active', True) and ts(x['start_utc']) > now]
    other = [x for x in todays if x not in live]

    if s['hit_rate'] is None:
        comparison = 'No decided signals yet.'
    else:
        diff = s['hit_rate'] - BREAK_EVEN
        comparison = f"{diff:+.1f} percentage points vs. {BREAK_EVEN:.1f}% break-even."

    # Use a stable mapping so empty requested categories are still visible.
    def grouped(field, mapping):
        return lambda x: mapping.get(x.get(field), x.get(field))

    sections = (
        table('By sport', entries, lambda x: x.get('sport', '').upper())
        + table('By market', entries, grouped('market', MARKETS), list(MARKETS.values()))
        + table('By signal type', entries, grouped('signal_type', TYPES), list(TYPES.values()))
        + table('By QISO agreement', entries, lambda x: AGREE[agreement(x)], list(AGREE.values()))
    )
    recent = sorted((x for x in entries if x.get('result') in ('win', 'loss', 'push')),
                    key=lambda x: x.get('start_utc') or '', reverse=True)[:20]
    recent_rows = []
    for x in recent:
        c = x.get('clv') or {}
        cv = {'beat': 'Beat close', 'worse': 'Worse', 'unchanged': 'Unchanged'}.get(c.get('status'), '—')
        recent_rows.append(
            f"<tr><th scope=\"row\">{e(x['label'])}<small>{e(x['date'])} · {e(x['sport'])}</small></th>"
            f"<td class=\"{'good' if x['result']=='win' else 'bad' if x['result']=='loss' else ''}\">{e(x['result'].capitalize())}</td>"
            f"<td>{e(price(x,x.get('closing')))}</td><td>{e(cv)}</td></tr>")

    updated = when(log.get('updated_utc'), full=True) if log.get('updated_utc') else 'not yet'
    live_html = ''.join(card(x, now) for x in live) or '<p class="muted">No live sharp signals recorded for today.</p>'
    other_html = (f'<details><summary>Other signals today ({len(other)})</summary>'
                  + ''.join(card(x, now) for x in other) + '</details>') if other else ''
    recent_html = ('<details><summary>Recent graded signals (latest 20)</summary><table><thead><tr>'
                   '<th>Signal</th><th>Result</th><th>Close</th><th>CLV</th></tr></thead><tbody>'
                   + ''.join(recent_rows) + '</tbody></table></details>') if recent else ''

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sharp Money Tracker | Rock City Read</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;color:#f1f5f9;font:15px/1.45 system-ui,-apple-system,sans-serif;background-color:#0b0d10;background-image:repeating-linear-gradient(27deg,#13171d 0 2px,transparent 2px 6px),repeating-linear-gradient(153deg,#101318 0 2px,#0b0d10 2px 6px)}}
.topbar{{padding:12px 16px;background:#08090b;border-bottom:1px solid #6e592b}}.brand{{font-weight:700;color:#f0b849;margin-bottom:6px}}
.nav-links{{display:flex;gap:4px;flex-wrap:wrap}}.nav-link{{color:#cbd5e1;text-decoration:none;padding:7px 9px;font-size:.85rem}}.nav-link.active{{color:#f0b849}}
main{{max-width:900px;margin:auto;padding:18px 12px 50px}}h1{{font-size:1.7rem;color:#f0b849;margin:4px 0}}h2{{font-size:1.25rem;color:#f0b849;margin:26px 0 10px}}h3{{font-size:1rem;margin:20px 0 6px}}
a{{color:#7dd3fc}}.muted{{color:#aeb6c2;font-size:.84rem}}.good{{color:#4ade80}}.bad{{color:#fca5a5}}.warn{{color:#fcd34d;font-size:.82rem}}
.kpis{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:16px 0}}.kpi,.signal,.panel{{background:rgba(12,14,18,.94);border:1px solid #51452b;border-radius:10px;padding:12px;min-width:0;overflow-wrap:anywhere}}
.kpi b{{display:block;font-size:1.45rem;margin-top:3px}}.signal{{margin:8px 0;font-size:.9rem}}.pick{{display:block;font-size:1.02rem;margin:3px 0}}.meta{{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;color:#cbd5e1;font-size:.78rem;margin-bottom:3px}}
table{{width:100%;border-collapse:collapse;background:rgba(12,14,18,.94);font-size:.83rem;table-layout:fixed}}th,td{{padding:8px 5px;text-align:right;border-bottom:1px solid #30343a;overflow-wrap:anywhere}}th:first-child{{text-align:left;width:37%}}thead th{{color:#f0b849;font-weight:600}}tbody th{{font-weight:500}}small{{display:block;color:#aeb6c2;font-weight:400;font-size:.7rem}}
summary{{cursor:pointer;padding:12px 0;color:#7dd3fc;font-weight:600}}.panel{{margin-top:18px}}@media(min-width:700px){{.kpis{{grid-template-columns:repeat(4,minmax(0,1fr))}}main{{padding:24px 20px 50px}}}}
</style></head>
<body><nav class="topbar"><div class="brand">Rock City Read · Powered by QISO</div><div class="nav-links">
<a class="nav-link" href="/">Home</a><a class="nav-link" href="/daily">Today's Picks</a><a class="nav-link" href="/record">Win-Loss</a><a class="nav-link active" href="/sharp">Sharp Money</a>
</div></nav>
<main id="sharp-money-tracker">
<h1>Sharp Money Tracker</h1>
<p class="muted">Research and tracking only — not betting advice. Separate from the official QISO record. Updated {e(updated)}.</p>
<div class="kpis">
<div class="kpi"><span class="muted">Record (W–L–P)</span><b>{record(s)}</b><span class="muted">{s['pending']} pending</span></div>
<div class="kpi"><span class="muted">Hit rate</span><b>{pct(s['hit_rate'])}</b><span class="muted">Break-even {BREAK_EVEN:.1f}%</span></div>
<div class="kpi"><span class="muted">Beat closing line</span><b>{pct(s['clv_rate'])}</b><span class="muted">{s['beat']} of {s['clv_n']} with closing data</span></div>
<div class="kpi"><span class="muted">Signals tracked</span><b>{s['signals']}</b><span class="muted">{s['graded']} graded</span></div>
</div>
<p>{e(comparison)}</p>
<p class="muted">Hit rate excludes pushes. The 52.4% break-even applies to standard −110 bets; moneylines have different break-even rates. Closing-line value (CLV): {s['beat']} better, {s['unchanged']} unchanged, {s['worse']} worse. Unchanged lines count in the CLV denominator.</p>
<div class="panel"><strong>Small samples:</strong> each segment needs about 30+ graded signals before it means much. Signals on the same game are related, so they are not all independent.</div>

<h2>Today's live signals ({len(live)})</h2>
<p class="muted">{e(today)} (Pacific). Games that have not started and still show a signal at the latest check.</p>
{live_html}{other_html}

<h2>Performance breakdown</h2>
<p class="muted">QISO agreement is recorded when the signal is first logged, using injury-adjusted picks and value leans.</p>
{sections}
{recent_html}

<div class="panel muted">
<p><strong>What counts:</strong> money share exceeds ticket share by at least {GAP_THRESHOLD:g} points, and/or the line moves from QISO's locked opener toward the side with fewer tickets by at least 0.5 points (spread) or 1 point (total). If both occur before the game starts, the signal is counted once as “Both”.</p>
<p><strong>Grading:</strong> each signal is graded against the line recorded when it first appeared. CLV compares that line with the latest saved pregame line. If no later pregame line was saved, CLV is unavailable.</p>
<p><strong>QISO agreement:</strong> for moneylines, QISO's value side is the team it rates higher than the market does; for spreads and totals, it compares QISO's projection with the line. Betting splits do not identify who placed the bets.</p>
</div>
</main></body></html>"""

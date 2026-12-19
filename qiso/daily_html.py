"""Render the daily QISO research report as clean, accessible HTML."""
from html import escape


def _fmt_interval(interval):
    if not interval or not isinstance(interval, (list, tuple)) or len(interval) != 2:
        return '—'
    try:
        return f"[{float(interval[0]):.1f}, {float(interval[1]):.1f}]"
    except Exception:
        return '—'


def _screen_badge(f):
    if f.get('score_probability_conflict'):
        return '<span class="badge conflict">CONFLICT — excluded</span>'
    return '<span class="badge ok">Research only</span>'


def _table(headers, rows, empty_msg, table_id=''):
    if not rows:
        return f'<p class="muted">{escape(empty_msg)}</p>'
    th = ''.join(f'<th>{escape(h)}</th>' for h in headers)
    trs = []
    for row in rows:
        lg = str(row[0]).upper() if row else ''
        tds = []
        for idx, cell in enumerate(row):
            if isinstance(cell, str) and cell.startswith('<span class="badge'):
                tds.append(f'<td>{cell}</td>')
            else:
                tds.append(f'<td>{escape(str(cell))}</td>')
        trs.append(f'<tr data-league="{escape(lg)}">' + ''.join(tds) + '</tr>')
    tid = f' id="{table_id}"' if table_id else ''
    return f'<div class="table"><table{tid}><thead><tr>{th}</tr></thead><tbody>' + ''.join(trs) + '</tbody></table></div>'


def _theme_css():
    try:
        from qiso.branding import theme_css
        return theme_css()
    except Exception:
        return ''


def _logo_html():
    try:
        from qiso.branding import logo_html
        return logo_html()
    except Exception:
        return ''


def render_daily_html(result):
    metrics = [
        [
            m['sport'].upper(),
            m.get('status', 'ok'),
            m.get('history_through', '—'),
            m.get('test_games', '—'),
            f"{float(m['accuracy']) * 100:.1f}%" if m.get('accuracy') is not None else '—',
            f"{float(m['log_loss']):.3f}" if m.get('log_loss') is not None else '—',
            f"{float(m['baseline_log_loss']):.3f}" if m.get('baseline_log_loss') is not None else '—',
        ]
        for m in result.get('metrics', [])
    ]
    forecasts = []
    for f in result.get('forecasts', []):
        sp = str(f.get('sport', '')).upper()
        draw_txt = f"{float(f['p_draw']) * 100:.1f}%" if sp == 'SOCCER' else '—'
        forecasts.append([
            sp,
            f.get('date', '—'),
            f.get('away_name', f.get('away_team', '—')),
            f.get('home_name', f.get('home_team', '—')),
            f"{float(f['away_score']):.1f}–{float(f['home_score']):.1f}",
            f"{float(f['home_spread']):+.1f}",
            f"{float(f['total']):.1f}",
            f"{float(f['p_home']) * 100:.1f}%",
            draw_txt,
            f"{float(f['p_away']) * 100:.1f}%",
            _screen_badge(f),
            _fmt_interval(f.get('margin_80pct_interval')),
            _fmt_interval(f.get('total_80pct_interval')),
        ])
    quotes = [
        [
            q.get('provider', '—'),
            q.get('contract_id', '—'),
            q.get('selection', '—'),
            f"{float(q['ask']):.3f}" if q.get('ask') is not None else '—',
            f"{float(q['edge_pp']):+.1f}" if q.get('edge_pp') is not None else '—',
            q.get('status', 'Unavailable') if q.get('status') == 'quoted' else q.get('reason', 'Unavailable'),
        ]
        for q in result.get('markets', [])
    ]
    n_fx = len(forecasts)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>QISO Full Model Report</title>
<style>
:root{{--bg:#0b1220;--panel:#111c30;--border:#263854;--text:#f8fafc;--muted:#cbd5e1;--gold:#e2c37e;}}
*{{box-sizing:border-box}}
body{{background:var(--bg);color:var(--text);font:16px/1.55 system-ui,-apple-system,sans-serif;margin:0}}
.topbar{{display:flex;justify-content:space-between;align-items:center;padding:16px 24px;background:#080e1a;border-bottom:1px solid var(--border);flex-wrap:wrap;gap:12px}}
.brand strong{{color:var(--gold);font-size:1.15rem}} .brand span{{color:var(--muted);font-size:.9rem;margin-left:6px}}
.nav-links{{display:flex;gap:10px}}
.nav-link{{color:var(--muted);text-decoration:none;padding:8px 14px;border-radius:10px;font-weight:600}}
.nav-link.active,.nav-link:hover{{background:var(--panel);color:var(--text)}}
main{{max-width:1180px;margin:24px auto;padding:0 20px 60px}}
h1,h2{{color:var(--gold)}}
.summary{{background:var(--panel);border:1px solid var(--border);border-radius:14px;padding:18px;margin:16px 0}}
.controls{{display:flex;gap:10px;flex-wrap:wrap;margin:14px 0}}
.controls input{{background:#0c1626;color:var(--text);border:1px solid var(--border);border-radius:10px;padding:10px 14px;min-width:240px}}
.pill{{background:#1e293b;color:var(--muted);border:1px solid var(--border);padding:7px 13px;border-radius:999px;cursor:pointer;font-weight:600}}
.pill.active{{background:var(--gold);color:#0b1220}}
.badge{{display:inline-block;padding:4px 10px;border-radius:999px;font-size:.8rem;font-weight:700}}
.badge.ok{{background:#064e3b;color:#a7f3d0}}
.badge.conflict{{background:#7f1d1d;color:#fecaca}}
.table{{overflow:auto;background:var(--panel);border:1px solid var(--border);border-radius:12px}}
table{{border-collapse:collapse;width:100%;white-space:nowrap}}
th,td{{text-align:left;padding:.65em .85em;border-bottom:1px solid #1e293b}}
th{{background:#0e192b;color:var(--gold)}}
.muted{{color:var(--muted)}}
{_theme_css()}
</style></head><body>
<nav class="topbar">
  <div class="brand"><strong>R · Rock City Read</strong> <span>QISO</span></div>
  <div class="nav-links">
    <a class="nav-link" href="/">Home</a>
    <a class="nav-link" href="/daily">Today's Picks</a>
    <a class="nav-link active" href="/daily/report">Full Model Report</a>
  </div>
</nav>
<main>
{_logo_html()}
<h1>QISO Full Model Report</h1>
<div class="summary">
  <strong>Plain-English Summary:</strong> Report for {escape(str(result.get('as_of', '')))} covering <strong>{n_fx} projected games</strong>. All numbers are rounded cleanly; non-soccer leagues hide the 0% draw column.
</div>
<h2>Historical holdout</h2>
{_table(['League', 'Status', 'History through', 'Test games', 'Accuracy', 'Log loss', 'Baseline'], metrics, 'No holdout results.')}
<h2>Score projections and win probabilities</h2>
<div class="controls">
  <input id="rep-search" type="text" placeholder="Search team or league..." oninput="filterRep()" />
  <button class="pill active" onclick="setRepLeague('ALL', this)">All</button>
  <button class="pill" onclick="setRepLeague('NFL', this)">NFL</button>
  <button class="pill" onclick="setRepLeague('NBA', this)">NBA</button>
  <button class="pill" onclick="setRepLeague('CFB', this)">CFB</button>
  <button class="pill" onclick="setRepLeague('CBB', this)">CBB</button>
  <button class="pill" onclick="setRepLeague('NHL', this)">NHL</button>
</div>
{_table(['League', 'Date', 'Away', 'Home', 'Score', 'Home spread', 'Total', 'Home win', 'Draw', 'Away win', 'Screen', 'Margin 80% interval', 'Total 80% interval'], forecasts, 'No scheduled fixtures in the input for this window.', table_id='forecast-table')}
<h2>Market observations</h2>
{_table(['Provider', 'Contract', 'Selection', 'Ask', 'Edge after fees (pp)', 'Status'], quotes, 'No reviewed market observations for this report.')}
</main>
<script>
let repLg = 'ALL';
function setRepLeague(lg, btn) {{
  repLg = lg;
  document.querySelectorAll('.controls .pill').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  filterRep();
}}
function filterRep() {{
  const q = document.getElementById('rep-search').value.toLowerCase();
  document.querySelectorAll('#forecast-table tbody tr').forEach(tr => {{
    const okL = repLg === 'ALL' || tr.dataset.league === repLg;
    const okQ = !q || tr.textContent.toLowerCase().includes(q);
    tr.style.display = (okL && okQ) ? '' : 'none';
  }});
}}
</script></body></html>"""

render = render_daily_html

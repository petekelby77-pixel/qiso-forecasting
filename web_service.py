"""Read-only deployment surface + voice/alert/archive/drift/parlay/share-card APIs."""
import html
import re
import json
import logging
import os
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from challenger.freeze import digest
from challenger.ledger_cli import verify
from challenger.prospective_ledger import Ledger
from challenger.ledger_db import backend_name, get_database_url, is_postgres_url, open_ledger_connection

try:
    from drift_detector import DEFAULT_DRIFT_PATH, run_from_ledger
    from injury_sync import DEFAULT_MERGED_PATH
    from line_move_alerts import DEFAULT_ALERTS_PATH, active_alerts, dismiss_alert
    from parlay_builder import build_parlay
    from prediction_loop import PredictionLoop
    from qiso_watchdog import DEFAULT_EVENTS, read_watchdog_stats
    from season_archive import DEFAULT_ARCHIVE_DIR, list_archives
    from share_card import DEFAULT_CARDS_DIR, generate_share_card
    from voice_commands import build_first_screen_data, route_voice_command, _load_latest_picks
    from weather_adjust import compute_weather_adjustment
except ImportError:
    DEFAULT_DRIFT_PATH = Path('logs/drift_alerts.json')
    DEFAULT_MERGED_PATH = Path('data/live/injuries_merged.json')
    DEFAULT_ALERTS_PATH = Path('logs/line_move_alerts.json')
    DEFAULT_EVENTS = Path('logs/watchdog_events.jsonl')
    DEFAULT_ARCHIVE_DIR = Path('data/season_archives')
    DEFAULT_CARDS_DIR = Path('outputs/share_cards')
    run_from_ledger = lambda **kw: {'alert_count': 0, 'spoken_summary': 'Stable.'}
    active_alerts = lambda *a, **kw: []
    dismiss_alert = lambda *a, **kw: None
    build_parlay = lambda legs, stake=100.0: {'n_legs': len(legs), 'stake': stake}
    PredictionLoop = None
    read_watchdog_stats = lambda *a, **kw: {'total_restarts': 0}
    list_archives = lambda *a, **kw: []
    generate_share_card = lambda **kw: {}
    build_first_screen_data = lambda **kw: {'lines': ['QISO', '', '', 'All clear.'], 'spoken_text': 'QISO all clear.'}
    route_voice_command = lambda q, **kw: {'intent': 'unavailable', 'spoken_text': 'Voice router unavailable.'}
    _load_latest_picks = lambda *a, **kw: []
    compute_weather_adjustment = lambda *a, **kw: {'points_changed': 0.0}

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / 'challenger/results/prospective_freeze.json'
DAILY = Path(os.environ.get('QISO_DAILY_DIR', str(ROOT / 'reports/daily')))
LIVE = Path(os.environ.get('QISO_LIVE_DIR', str(ROOT / 'data/live')))
_LOOP_SESSIONS = {}


def ledger_status(path, manifest, database_url=None):
    use_pg = is_postgres_url(database_url)
    if not use_pg and not path:
        return {'state': 'not_configured', 'backend': 'sqlite', 'persistent': False, 'sports': {}}
    try:
        db = open_ledger_connection(
            path=None if use_pg else path,
            database_url=database_url if use_pg else None,
            read_only=True,
            init_schema=False,
            timeout=3,
        )
        try:
            ledger = Ledger.__new__(Ledger)
            ledger.db = db
            ledger.version = digest(manifest)
            return {
                'state': 'available',
                'backend': db.backend,
                'persistent': db.backend == 'postgres',
                'sports': ledger.report(),
                'timestamp_provenance': 'locally asserted',
            }
        finally:
            db.close()
    except Exception:
        return {
            'state': 'unavailable',
            'backend': 'postgres' if use_pg else 'sqlite',
            'persistent': use_pg,
            'sports': {},
        }


def market_status(path):
    """Read-only aggregate; never create a database or expose contract details."""
    if not path:
        return {'state': 'not_configured'}
    try:
        db = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=2)
        try:
            db.execute('BEGIN')
            rows = db.execute(
                "SELECT COALESCE(result,'pending'),COUNT(*) FROM "
                "(SELECT DISTINCT provider,contract FROM observations) "
                "LEFT JOIN outcomes USING(provider,contract) GROUP BY 1"
            ).fetchall()
            count, latest = db.execute('SELECT COUNT(*),MAX(observed) FROM observations').fetchone()
            return {
                'state': 'available',
                'contracts': {**dict.fromkeys(('pending', 'won', 'lost', 'void'), 0), **dict(rows)},
                'observations': count,
                'latest_observed': latest,
                'timestamp_provenance': 'locally asserted',
                'verified_advantage': False,
            }
        finally:
            db.close()
    except (sqlite3.Error, ValueError, TypeError):
        return {'state': 'unavailable'}


def status():
    m = verify(ROOT, MANIFEST)
    return {
        'status': 'research_only',
        'live_feed': 'not_connected',
        'sports': {
            k: {
                'historical_rows': v['archive_rows'],
                'last_archive_date': v['last_archive_date'],
                'candidate': v['candidate'],
            }
            for k, v in m['sports'].items()
        },
        'market_status': market_status(os.environ.get('QMI_LEDGER_PATH')),
        'prospective_status': ledger_status(os.environ.get('QISO_LEDGER_PATH'), MANIFEST, database_url=get_database_url()),
    }


def _shared_nav(active: str = 'home') -> str:
    items = [
        ('home', '/', 'Home'),
        ('daily', '/daily', "Today's Picks"),
        ('pros', '/pros-picks', 'Pros Picks'),
        ('opening', '/opening-lines', 'Opening Lines'),
        ('report', '/daily/report', 'Full Model Report'),
        ('versus', '/versus', 'Human vs Model'),
        ('record', '/record', 'Win-Loss'),
        ('crypto', '/crypto', 'Crypto'),
    ]
    links = []
    for key, href, label in items:
        cls = 'nav-link' + (' pros-glow' if href == '/pros-picks' else '') + (' active' if key == active else '')
        links.append(f'<a class="{cls}" href="{href}">{label}</a>')
    return (
        '<nav class="topbar">'
        '<div class="brand"><strong>R · Rock City Read</strong> <span>QISO</span></div>'
        '<div class="nav-links">' + ''.join(links) + '</div>'
        '</nav>'
    )


def page(s):
    fs = build_first_screen_data(check_server=False)
    lines = fs['lines']
    wd = read_watchdog_stats(DEFAULT_EVENTS)
    act_alerts = active_alerts(DEFAULT_ALERTS_PATH)
    drift_info = {'alert_count': 0, 'spoken_summary': 'All tracked sports are stable.'}
    if DEFAULT_DRIFT_PATH.exists():
        try:
            drift_info = json.loads(DEFAULT_DRIFT_PATH.read_text(encoding='utf-8'))
        except Exception:
            pass

    ps = s.get('prospective_status', {}).get('sports', {})
    total_settled = sum(int(v.get('settled', 0)) for v in ps.values()) if isinstance(ps, dict) else 0
    sport_cards = []
    for sp, info in s.get('sports', {}).items():
        settled_n = int(ps.get(sp, {}).get('settled', 0)) if isinstance(ps, dict) else 0
        sport_cards.append(
            f'<div class="card"><h3>{html.escape(sp)}</h3>'
            f'<p class="big">{settled_n} settled games</p>'
            f'<p class="muted">History: {int(info["historical_rows"]):,} games through {html.escape(str(info["last_archive_date"]))}</p>'
            f'</div>'
        )

    alert_banner = ''
    if act_alerts:
        first_a = act_alerts[0]
        alert_banner = (
            '<div id="alert-banner" class="alert-banner">'
            f'<div><strong>Line Move Alert ({len(act_alerts)}):</strong> {html.escape(first_a["spoken_summary"])}</div>'
            f'<button class="btn-small" onclick="dismissAlerts()">Dismiss</button>'
            '</div>'
        )

    drift_badge_cls = 'pill warn' if drift_info.get('alert_count', 0) > 0 else 'pill ok'
    drift_badge_txt = (
        f"Drift Alert: {drift_info['alert_count']} sport(s)"
        if drift_info.get('alert_count', 0) > 0
        else "Model Drift: Stable"
    )

    summary_json = html.escape(json.dumps(s['prospective_status'], indent=2))
    market_json = html.escape(json.dumps(s.get('market_status', {}), indent=2))
    spoken_js = json.dumps(fs['spoken_text'])
    spread_subrow = _spread_subrow_html(fs)

    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Rock City Read | QISO</title>
<style>
:root{{--bg:#0b1220;--panel:#111c30;--border:#263854;--text:#f8fafc;--muted:#cbd5e1;--gold:#e2c37e;--green:#10b981;--amber:#f59e0b;--red:#ef4444;}}
*{{box-sizing:border-box}}
body{{background:var(--bg);color:var(--text);font:18px/1.55 system-ui,-apple-system,sans-serif;margin:0;padding:0}}
.topbar{{display:flex;justify-content:space-between;align-items:center;padding:16px 24px;background:#080e1a;border-bottom:1px solid var(--border);flex-wrap:wrap;gap:12px}}
.brand strong{{color:var(--gold);font-size:1.15rem}} .brand span{{color:var(--muted);font-size:.9rem;margin-left:6px}}
.nav-links{{display:flex;gap:10px;flex-wrap:wrap}}
.nav-link{{color:var(--muted);text-decoration:none;padding:8px 14px;border-radius:10px;font-weight:600}}
.nav-link.active,.nav-link:hover{{background:var(--panel);color:var(--text)}}
main{{max-width:980px;margin:28px auto;padding:0 20px 60px}}
.first-screen{{background:var(--panel);border:2px solid var(--border);border-radius:20px;padding:28px;margin-bottom:24px}}
.four-lines{{list-style:none;padding:0;margin:0 0 22px 0;display:grid;gap:14px}}
.four-lines li{{background:#0c1626;border-left:4px solid var(--gold);padding:14px 18px;border-radius:10px;font-size:1.15rem}}
.btn-row{{display:flex;gap:12px;flex-wrap:wrap;align-items:center}}
button,.btn{{background:var(--gold);color:#0b1220;border:none;padding:12px 20px;border-radius:12px;font-size:1rem;font-weight:700;cursor:pointer;text-decoration:none;display:inline-block}}
.btn-sec{{background:#1e293b;color:var(--text);border:1px solid var(--border)}}
.btn-small{{background:#1e293b;color:var(--text);border:1px solid var(--border);padding:6px 12px;border-radius:8px;font-size:.9rem;cursor:pointer}}
.hidden-dash{{display:none;margin-top:24px}}
.hidden-dash.open{{display:block}}
.alert-banner{{background:#451a03;border:1px solid var(--amber);color:#fef3c7;padding:14px 18px;border-radius:14px;display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:18px}}
.voice-bar{{background:var(--panel);border:1px solid var(--border);border-radius:16px;padding:16px;margin:18px 0;display:flex;gap:10px;flex-wrap:wrap;align-items:center}}
.voice-bar input{{flex:1;min-width:220px;background:#0c1626;color:var(--text);border:1px solid var(--border);border-radius:10px;padding:12px 14px;font-size:1rem}}
.voice-reply{{margin-top:10px;color:#a7f3d0;font-weight:500}}
.banner{{background:var(--panel);border:1px solid var(--border);border-radius:16px;padding:22px;margin-bottom:20px}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px;margin:16px 0}}
.card{{background:var(--panel);border:1px solid var(--border);border-radius:14px;padding:18px}}
.card h3{{margin:0 0 6px 0;color:var(--gold)}}
.big{{font-size:1.25rem;font-weight:700;margin:4px 0}}
.muted{{color:var(--muted);font-size:.92rem;margin:4px 0}}
.pill{{display:inline-block;padding:6px 12px;border-radius:999px;font-size:.88rem;font-weight:700;margin-right:8px}}
.pill.ok{{background:#064e3b;color:#a7f3d0}} .pill.warn{{background:#78350f;color:#fde68a}}
{_spread_css()}
details{{background:var(--panel);border:1px solid var(--border);border-radius:14px;padding:14px 18px;margin-top:24px}}
summary{{cursor:pointer;font-weight:700;color:var(--gold)}}
pre{{overflow:auto;background:#080e1a;padding:12px;border-radius:10px;font-size:.85rem}}
{_logo_css()}
</style></head><body>
{_shared_nav('home')}
<main>
{_logo_html()}
{alert_banner}
<section class="first-screen" id="first-screen" aria-label="Four-Line First Screen">
  <ol class="four-lines">
    <li id="line-1">{html.escape(lines[0])}</li>
    <li id="line-2">{html.escape(lines[1])}</li>
    <li id="line-3">{html.escape(lines[2])}{spread_subrow}</li>
    <li id="line-4">{html.escape(lines[3])}</li>
  </ol>
  <div class="btn-row">
    <button onclick="readFirstScreen()">Read Aloud</button>
    <button class="btn-sec" id="toggle-dash-btn" onclick="openFullDashboard()">Open Full Dashboard</button>
    <a class="btn btn-sec" href="/daily">See Today's Top Picks &rarr;</a>
  </div>
</section>

<div id="full-dashboard" class="hidden-dash">
  <section class="voice-bar" aria-label="Voice Command Bar">
    <button onclick="startVoiceListen()">Tap to Speak</button>
    <input id="voice-input" type="text" placeholder="Say: show picks, lock it, what moved, my record, or health" />
    <button class="btn-sec" onclick="sendVoiceCommand()">Ask</button>
    <div id="voice-reply" class="voice-reply"></div>
  </section>

  <section class="banner">
    <h2 style="margin-top:0;color:var(--gold)">Quick Summary</h2>
    <p>QISO is running in paper-research mode with <strong>{total_settled:,} settled games</strong> tracked across six leagues. Watchdog restarts logged: <strong>{wd['total_restarts']}</strong>.</p>
    <div>
      <span class="pill ok">Server Healthy</span>
      <span class="{drift_badge_cls}">{html.escape(drift_badge_txt)}</span>
    </div>
  </section>

  <h2 style="color:var(--gold)">Leagues Tracked</h2>
  <div class="cards">{''.join(sport_cards)}</div>

  <details>
    <summary>Show technical data (Prospective paper ledger &amp; QMI market ledger)</summary>
    <h3>Prospective paper ledger</h3>
    <pre>{summary_json}</pre>
    <h3>QMI market ledger</h3>
    <pre>{market_json}</pre>
  </details>
  <p class="muted" style="margin-top:18px">Paper research only. No betting functionality.</p>
</div>
</main>
<script>
const FIRST_SCREEN_SPOKEN = {spoken_js};
function speak(txt) {{
  if ('speechSynthesis' in window) {{
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(new SpeechSynthesisUtterance(txt));
  }}
}}
function readFirstScreen() {{ speak(FIRST_SCREEN_SPOKEN); }}
function openFullDashboard() {{
  const el = document.getElementById('full-dashboard');
  el.classList.add('open');
  document.getElementById('toggle-dash-btn').style.display = 'none';
}}
async function sendVoiceCommand(cmd) {{
  const q = cmd || document.getElementById('voice-input').value;
  if (!q) return;
  const r = await fetch('/api/voice?q=' + encodeURIComponent(q));
  const d = await r.json();
  document.getElementById('voice-reply').textContent = d.spoken_text || '';
  speak(d.spoken_text || '');
}}
function startVoiceListen() {{
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) {{ alert('Voice recognition is not supported in this browser; type your question in the box.'); return; }}
  const rec = new SR(); rec.lang = 'en-US';
  rec.onresult = (e) => {{ const t = e.results[0][0].transcript; document.getElementById('voice-input').value = t; sendVoiceCommand(t); }};
  rec.start();
}}
async function dismissAlerts() {{
  await fetch('/api/alerts/dismiss', {{method:'POST', headers:{{'Content-Type':'application/json'}}, body:JSON.stringify({{id:'all'}})}});
  const b = document.getElementById('alert-banner'); if (b) b.remove();
}}
</script></body></html>'''


def _spread_json(r):
    """Structured spread fields for a live pick JSON row."""
    try:
        from qiso.spread_display import spread_fields
        f = spread_fields(r)
        return {k: f[k] for k in ('market_spread', 'pick_spread', 'pick_spread_label',
                                 'spread_signal_status', 'spread_signal_label')}
    except Exception:
        return {'market_spread': None, 'pick_spread': None, 'pick_spread_label': '—',
                'spread_signal_status': 'market_only', 'spread_signal_label': 'Market line'}


def _spread_css():
    try:
        from qiso.spread_display import SPREAD_CSS
        return SPREAD_CSS
    except Exception:
        return ''


def _spread_subrow_html(fs):
    """Spread sub-row inside Line 3 of the four-line screen (lines list stays exactly 4 strings)."""
    try:
        from qiso.spread_display import spread_badge_html
        sp = fs.get('spread')
        if not isinstance(sp, dict) or not fs.get('best_pick'):
            return ''
        label = sp.get('pick_spread_label') or '—'
        return ('<div class="spread-subrow" id="line-3-spread"><span class="spread-key">Spread:</span> '
                f'<strong class="spread-pick">{html.escape(str(label))}</strong> {spread_badge_html(sp)}</div>')
    except Exception:
        return ''


def _logo_html():
    try:
        from qiso.branding import logo_html
        return logo_html()
    except Exception:
        return ''


def _logo_css():
    try:
        from qiso.branding import theme_css
        return theme_css()
    except Exception:
        return ''


STATIC_DIR = ROOT / 'static'
_STATIC_TYPES = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png',
                 '.webp': 'image/webp', '.svg': 'image/svg+xml', '.ico': 'image/x-icon'}


def latest_daily():
    """Newest generated daily research report (HTML), or None when none exists."""
    try:
        pages = sorted(p for p in DAILY.glob('*.html') if p.is_file() and p.name != 'live_board.html')
    except OSError:
        return None
    return pages[-1] if pages else None


def live_json():
    out = {}
    for name in ('feeds_status', 'live_status'):
        try:
            out[name] = json.loads((LIVE / f'{name}.json').read_text())
        except (OSError, ValueError):
            out[name] = None
    return out


_INTUITION_ENTRY_RE = re.compile(r'^/api/intuition/([A-Za-z0-9_-]+)$')
_INTUITION_GRADE_RE = re.compile(r'^/api/intuition/([A-Za-z0-9_-]+)/grade$')


def _add_home_changes(doc):
    try:
        from qiso.daily_changes_view import inject
        doc = inject(doc, 'home')
    except Exception:
        import traceback
        traceback.print_exc()
    try:
        from qiso.run_status import badge_html
        if 'id="qiso-run-status"' not in doc:
            badge = badge_html()
            i = doc.rfind('</body>')
            doc = doc[:i] + badge + doc[i:] if i >= 0 else doc + badge
    except Exception:
        import traceback
        traceback.print_exc()
    return doc


class Handler(BaseHTTPRequestHandler):
    def _send(self, body, ctype, code=200):
        # Add About and History links to the shared navigation.
        if isinstance(body, (bytes, bytearray)) and 'html' in str(ctype).lower() and code == 200:
            try:
                from qiso.extra_nav import add_links
                body = add_links(bytes(body).decode('utf-8'), urlparse(self.path).path).encode('utf-8')
            except Exception:
                pass
        # NB-32: official Rock City Read Open Graph / Twitter link-preview tags on every HTML page.
        if isinstance(body, (bytes, bytearray)) and 'html' in str(ctype).lower() and code == 200:
            try:
                from qiso.link_preview import apply_link_preview
                body = apply_link_preview(bytes(body).decode('utf-8'), urlparse(self.path).path).encode('utf-8')
            except Exception:
                pass
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self):
        n = int(self.headers.get('Content-Length', '0') or 0)
        if n <= 0:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode('utf-8'))
        except Exception:
            return {}

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path.startswith('/static/'):
            name = path[len('/static/'):]
            target = (STATIC_DIR / name).resolve()
            ctype = _STATIC_TYPES.get(target.suffix.lower())
            if ('/' in name or '\\' in name or not name or name.startswith('.') or ctype is None
                    or target.parent != STATIC_DIR.resolve() or not target.is_file()):
                self.send_error(404)
                return
            self._send(target.read_bytes(), ctype)
            return

        if path in ('/daily', '/daily/report'):
            board = DAILY / 'live_board.html'
            target = board if path == '/daily' and board.is_file() else latest_daily()
            if target is None:
                self.send_error(404, 'No daily report generated yet')
                return
            body = target.read_bytes()
            # CLV badges on every pick (qiso/clv_badges.py); falls back to the plain page on any error.
            try:
                from qiso.clv_badges import inject_daily_clv, inject_report_clv
                doc = body.decode('utf-8')
                doc = inject_daily_clv(doc) if target == board else inject_report_clv(doc)
                body = doc.encode('utf-8')
            except Exception:
                doc = body.decode('utf-8', 'replace')
            # RCR logo + carbon-fiber theme on stored report pages generated before the redesign.
            try:
                from qiso.branding import apply_branding
                doc = apply_branding(doc)
                body = doc.encode('utf-8')
                # NB-29 sport folder tabs + day sub-tabs on /daily.
                if target == board:
                    try:
                        from qiso.hud_tabs import apply_daily_tabs
                        doc = apply_daily_tabs(doc)
                        body = doc.encode('utf-8')
                    except Exception:
                        pass
                    try:
                        from qiso.tools_pages import inject_edge_meters
                        doc = inject_edge_meters(doc)
                        body = doc.encode('utf-8')
                    except Exception:
                        pass
                    try:
                        from qiso.sparklines import inject_sparklines
                        doc = inject_sparklines(doc)
                        body = doc.encode('utf-8')
                    except Exception:
                        pass
                    try:
                        from qiso.versus import collapse_daily_details
                        doc = collapse_daily_details(doc)
                        body = doc.encode('utf-8')
                    except Exception:
                        pass
                    try:
                        # NB-34: +3% no-vig edge-only filter toggle on /daily.
                        from qiso.edge_filter import inject_daily_edge_filter
                        doc = inject_daily_edge_filter(doc)
                        body = doc.encode('utf-8')
                    except Exception:
                        pass
                    try:
                        # NB-49: 'injury data stale' flag on rows whose injury feed is unavailable;
                        # CFB rows show the fresh KOOGA bowl availability when ESPN's CFB feed is stale.
                        from qiso.injury_adjust import inject_daily_injury_flags
                        doc = inject_daily_injury_flags(doc)
                        body = doc.encode('utf-8')
                    except Exception:
                        pass
            except Exception:
                pass
            if target != board:
                try:
                    from qiso.versus import inject_report_nav
                    doc = inject_report_nav(body.decode('utf-8'))
                    try:
                        from qiso.branding import apply_hud
                        doc = apply_hud(doc)
                    except Exception:
                        pass
                    body = doc.encode('utf-8')
                except Exception:
                    pass
            if target == board:
                try:
                    from qiso.sharp_totals import inject_daily
                    body = inject_daily(body.decode('utf-8'), daily=DAILY).encode('utf-8')
                except Exception:
                    pass
                try:
                    from qiso.market_disagree import inject_daily as inject_market_disagree
                    body = inject_market_disagree(body.decode('utf-8'), daily=DAILY).encode('utf-8')
                except Exception:
                    pass
                try:
                    from qiso.phase1_rules import inject_daily_phase1
                    body = inject_daily_phase1(body.decode('utf-8'), daily=DAILY).encode('utf-8')
                except Exception:
                    pass
            if path == '/daily':
                try:
                    from qiso.daily_changes_view import inject as inject_daily_changes
                    body = inject_daily_changes(body.decode('utf-8'), 'daily').encode('utf-8')
                except Exception:
                    import traceback
                    traceback.print_exc()
            self._send(body, 'text/html; charset=utf-8')
            return

        if path == '/api/sharp-totals':
            try:
                from qiso import sharp_totals
                since = (qs.get('since') or [None])[0]
                if since:
                    from datetime import date
                    since = date.fromisoformat(since).isoformat()
                history = sharp_totals.load_history(since=since)
                if (qs.get('history') or [''])[0] == '1':
                    data = {'snapshots': history}
                else:
                    data = {'games': sharp_totals.latest_games(history),
                            'last_capture': history[-1].get('captured_at_utc') if history else None,
                            'status': history[-1].get('status') if history else {}}
                self._send(json.dumps(data, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8')
            except Exception:
                self._send(json.dumps({'error': 'Sharp Totals unavailable'}).encode(), 'application/json', 503)
            return

        if path == '/api/clv':
            try:
                from qiso.clv_badges import get_dashboard_clv_summary
                try:
                    limit = int((qs.get('limit') or ['20'])[0])
                except ValueError:
                    limit = 20
                data = get_dashboard_clv_summary(recent_limit=max(1, min(limit, 500)))
                self._send(json.dumps(data).encode(), 'application/json')
            except Exception:
                self.send_error(503, 'CLV summary unavailable')
            return

        if path == '/api/confidence-map':
            try:
                from qiso.confidence_map import load_confidence_map
                self._send(json.dumps(load_confidence_map()).encode(), 'application/json')
            except Exception:
                self.send_error(503, 'Confidence map unavailable')
            return

        if path == '/api/bet-log':
            try:
                from qiso.bet_log import read_bet_log
                limit = int((qs.get('limit') or ['10'])[0])
                data = read_bet_log(limit=limit, date=(qs.get('date') or [None])[0],
                                    rule_status=(qs.get('status') or [None])[0])
                self._send(json.dumps(data).encode(), 'application/json')
            except Exception:
                self.send_error(503, 'Bet log unavailable')
            return

        if path == '/api/line-shop':
            # Multi-book line-shopping scan (qiso/line_shopper.py). Cached for 5 minutes so
            # repeated requests do not hammer the public odds feeds.
            try:
                import time as _time
                from datetime import date as _date
                from qiso import line_shopper as _ls
                day_s = (qs.get('date') or [None])[0]
                day = _date.fromisoformat(day_s) if day_s else None
                gap = float((qs.get('gap') or ['0.015'])[0])
                min_edge = float((qs.get('min_edge') or ['0.015'])[0])
                key = (day_s, gap, min_edge)
                cache = getattr(self.server, '_line_shop_cache', None)
                if cache is None:
                    cache = self.server._line_shop_cache = {}
                hit = cache.get(key)
                if hit and _time.time() - hit[0] < 300:
                    out = hit[1]
                else:
                    out = _ls.scan(day, cfg=_ls.ShopConfig(gap_threshold=gap, min_edge=min_edge))
                    out = {k: v for k, v in out.items() if k != 'rows'} if (qs.get('full') or ['0'])[0] != '1' else out
                    cache[key] = (_time.time(), out)
                self._send(json.dumps(out).encode(), 'application/json')
            except Exception as exc:
                self._send(json.dumps({'error': 'line-shop scan unavailable', 'detail': f'{type(exc).__name__}: {exc}'}).encode(),
                           'application/json', 503)
            return

        if path == '/api/live':
            self._send(json.dumps(live_json()).encode(), 'application/json')
            return

        if path == '/api/first-screen':
            self._send(json.dumps(build_first_screen_data()).encode(), 'application/json')
            return

        if path == '/api/voice':
            q = (qs.get('q') or [''])[0]
            res = route_voice_command(q)
            self._send(json.dumps(res).encode(), 'application/json')
            return

        if path == '/api/alerts':
            self._send(json.dumps({'alerts': active_alerts(DEFAULT_ALERTS_PATH)}).encode(), 'application/json')
            return

        if path == '/api/archives':
            self._send(json.dumps({'archives': list_archives(DEFAULT_ARCHIVE_DIR)}).encode(), 'application/json')
            return

        if path == '/api/drift':
            if DEFAULT_DRIFT_PATH.exists():
                data = json.loads(DEFAULT_DRIFT_PATH.read_text(encoding='utf-8'))
            else:
                data = run_from_ledger(output_path=None)
            self._send(json.dumps(data).encode(), 'application/json')
            return

        if path == '/api/injuries':
            if DEFAULT_MERGED_PATH.exists():
                data = json.loads(DEFAULT_MERGED_PATH.read_text(encoding='utf-8'))
            else:
                data = {'total_records': 0, 'records': []}
            self._send(json.dumps(data).encode(), 'application/json')
            return

        if path == '/api/weather':
            team = (qs.get('team') or ['CIN'])[0]
            raw_tot = float((qs.get('total') or ['45.0'])[0])
            rec = compute_weather_adjustment(team, raw_tot, conditions=None)
            self._send(json.dumps(rec).encode(), 'application/json')
            return

        if path == '/api/share-card':
            game = (qs.get('game') or ['Packers @ Dolphins'])[0]
            league = (qs.get('league') or ['NFL'])[0]
            call = (qs.get('call') or ['Packers ML'])[0]
            tier = (qs.get('tier') or ['Tier A'])[0]
            meta = generate_share_card(game=game, league=league, call=call, confidence=tier, output_dir=DEFAULT_CARDS_DIR)
            if (qs.get('format') or ['json'])[0] == 'png':
                self._send(Path(meta['path']).read_bytes(), 'image/png')
            else:
                self._send(json.dumps(meta).encode(), 'application/json')
            return

        if path == '/dashboard-preview':
            try:
                from qiso.dashboard_preview import render_dashboard_preview
                self._send(render_dashboard_preview().encode('utf-8'), 'text/html; charset=utf-8')
            except Exception:
                logging.exception('Dashboard preview failed')
                self.send_error(503, 'Dashboard preview unavailable')
            return

        if path == '/simulator':
            try:
                from qiso.simulator import render_simulator_page
                self._send(render_simulator_page().encode('utf-8'), 'text/html; charset=utf-8')
            except Exception:
                self.send_error(503, 'Simulator unavailable')
            return

        if path == '/injuries':
            try:
                from qiso.injury_report import render_injury_report_page
                self._send(render_injury_report_page().encode('utf-8'), 'text/html; charset=utf-8')
            except Exception:
                self.send_error(503, 'Injury Report unavailable')
            return

        if path == '/api/injury-report':
            try:
                from qiso.injury_report import report_json
                self._send(json.dumps(report_json(), default=str).encode(), 'application/json')
            except Exception:
                self.send_error(503, 'Injury Report unavailable')
            return

        if path == '/record':
            try:
                from qiso.record import render_record_page
                doc = render_record_page()
                try:
                    from qiso.phase1_rules import inject_record_phase1
                    doc = inject_record_phase1(doc)
                except Exception:
                    pass
                self._send(doc.encode('utf-8'), 'text/html; charset=utf-8')
            except Exception:
                self.send_error(503, 'Win-loss tracker unavailable')
            return

        if path in ('/pros-picks', '/pros'):
            try:
                from qiso.pros_picks import render_pros_picks_page
                self._send(render_pros_picks_page().encode('utf-8'), 'text/html; charset=utf-8')
            except Exception:
                self.send_error(503, 'Pros Picks unavailable')
            return

        if path == '/opening-lines':
            try:
                from qiso.opening_lines import render_opening_lines_page
                self._send(render_opening_lines_page().encode('utf-8'), 'text/html; charset=utf-8')
            except Exception:
                self.send_error(503, 'Opening Line Report unavailable')
            return

        if path == '/kalshi-benchmark':
            try:
                from qiso.kalshi_benchmark import render_kalshi_benchmark_page
                self._send(render_kalshi_benchmark_page().encode('utf-8'), 'text/html; charset=utf-8')
            except Exception:
                self.send_error(503, 'Kalshi Benchmark unavailable')
            return

        if path == '/crypto':
            try:
                from qiso.crypto_page import render_crypto_page
                self._send(render_crypto_page().encode('utf-8'), 'text/html; charset=utf-8')
            except Exception:
                self.send_error(503, 'Crypto Forecast Tracker unavailable')
            return

        if path == '/api/kalshi-benchmark':
            try:
                from qiso.kalshi_benchmark import api_payload
                self._send(json.dumps(api_payload(), default=str, allow_nan=False).encode('utf-8'),
                           'application/json; charset=utf-8')
            except Exception:
                self.send_error(503, 'Kalshi Benchmark unavailable')
            return

        if path == '/intuition':
            try:
                from qiso.intuition import render_intuition_page
                self._send(render_intuition_page().encode('utf-8'), 'text/html; charset=utf-8')
            except Exception:
                logging.exception('Human Intuition handler failed')
                self.send_error(503, 'Human Intuition unavailable')
            return


        if path == '/api/intuition/export':
            try:
                from qiso.intuition import export_backup
                body = json.dumps(export_backup(), default=str).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Disposition', 'attachment; filename="human_intuition_backup.json"')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except Exception:
                logging.exception('Human Intuition handler failed')
                self.send_error(503, 'Human Intuition unavailable')
            return

        if path == '/api/intuition':
            try:
                from qiso.intuition import api_payload
                self._send(json.dumps(api_payload(), default=str).encode(), 'application/json')
            except Exception:
                logging.exception('Human Intuition handler failed')
                self.send_error(503, 'Human Intuition unavailable')
            return

        if path in ('/sharp', '/api/sharp-signals'):
            try:
                if path == '/sharp':
                    from qiso.sharp_tracker_page import render as render_sharp
                    self._send(render_sharp().encode('utf-8'), 'text/html; charset=utf-8')
                else:
                    from qiso.sharp_tracker import read_log as read_sharp_log
                    self._send(json.dumps(read_sharp_log(), separators=(',', ':')).encode('utf-8'),
                               'application/json; charset=utf-8')
            except Exception:
                import traceback
                traceback.print_exc()
                self.send_error(503, 'Sharp Money Tracker unavailable')
            return

        if path in ('/about', '/history/journal', '/api/run-status'):
            try:
                if path == '/about':
                    from qiso.about_page import render as render_about
                    doc = render_about()
                elif path == '/history/journal':
                    from qiso.tools_pages import render_history_page
                    doc = render_history_page()
                elif path == '/history':
                    from qiso.pick_history import render as render_history
                    doc = render_history(qs)
                else:
                    from qiso.run_status import evaluate
                    self._send(json.dumps(evaluate()).encode('utf-8'), 'application/json; charset=utf-8')
                    return
                self._send(doc.encode('utf-8'), 'text/html; charset=utf-8')
            except Exception:
                import traceback
                traceback.print_exc()
                self.send_error(503, 'Page unavailable')
            return

        if path in ('/bankroll', '/lab', '/history', '/versus'):
            try:
                from qiso import tools_pages
                doc = {'/bankroll': tools_pages.render_bankroll_page, '/lab': tools_pages.render_lab_page,
                       '/history': tools_pages.render_history_page,
                       '/versus': tools_pages.render_versus_page}[path]()
                self._send(doc.encode('utf-8'), 'text/html; charset=utf-8')
            except Exception:
                self.send_error(503, 'Tool page unavailable')
            return

        if path == '/api/kalshi-quote':
            try:
                from qiso.command_center import kalshi_quote
                data, code = kalshi_quote(qs)
            except Exception:
                data, code = {'ok': False, 'error': 'Kalshi quote is temporarily unavailable.'}, 503
            self._send(json.dumps(data, allow_nan=False).encode('utf-8'), 'application/json; charset=utf-8', code)
            return

        if path == '/' and (qs.get('view') or [''])[0] != 'classic':
            try:
                from qiso.command_center import render as render_command_center
                doc = render_command_center(daily=DAILY, live=LIVE)
                doc = _add_home_changes(doc)
                self._send(doc.encode('utf-8'), 'text/html; charset=utf-8')
                return
            except Exception:
                import traceback
                traceback.print_exc()
                # Preserve access to the original homepage if the new view fails.

        if path == '/classic':
            path = '/'

        if path not in ('/', '/healthz', '/api/status'):
            self.send_error(404)
            return

        try:
            s = status()
        except Exception:
            self.send_error(503, 'Archive verification failed')
            return

        if path == '/':
            doc = page(s)
            # CLV Tracker section below the 4-line first screen (the 4 lines themselves are untouched).
            try:
                from qiso.clv_badges import inject_home_clv
                doc = inject_home_clv(doc)
                try:
                    from qiso.tools_pages import inject_close_compare
                    doc = inject_close_compare(doc)
                except Exception:
                    pass
            except Exception:
                pass
            # NB-29 futuristic HUD pass (fonts, HUD bar, laser-framed logo) on the homepage.
            try:
                from qiso.branding import apply_hud
                doc = apply_hud(doc)
            except Exception:
                pass
            # NB-29 homepage sport folder buttons linking to /daily?sport=...
            try:
                from qiso.hud_tabs import inject_home_sports
                doc = inject_home_sports(doc)
            except Exception:
                pass
            try:
                from qiso.tools_pages import inject_streak
                doc = inject_streak(doc)
            except Exception:
                pass
            try:
                from qiso.tools_pages import inject_brief_tabs
                doc = inject_brief_tabs(doc)
            except Exception:
                pass
            try:
                from qiso.versus import tighten_home
                doc = tighten_home(doc)
            except Exception:
                pass
            doc = _add_home_changes(doc)
            self._send(doc.encode(), 'text/html; charset=utf-8')
            return
        body = json.dumps({'ok': True} if path == '/healthz' else s).encode()
        self._send(body, 'text/html; charset=utf-8' if path == '/' else 'application/json')

    def _intuition_grade(self, entry_id, payload):
        try:
            from qiso.intuition import grade_entry
            grade = payload.get('grade') if isinstance(payload, dict) else None
            entry, err, code = grade_entry(entry_id, grade)
            if err:
                self._send(json.dumps({'ok': False, 'error': err}).encode(), 'application/json', code)
                return
            self._send(json.dumps({'ok': True, 'entry': entry}, default=str).encode(), 'application/json')
        except Exception:
            logging.exception('Human Intuition grade handler failed')
            self.send_error(503, 'Human Intuition unavailable')

    def do_PATCH(self):
        path = urlparse(self.path).path
        m = _INTUITION_ENTRY_RE.match(path)
        if not m:
            self.send_error(404)
            return
        self._intuition_grade(m.group(1), self._read_json_body())

    def do_DELETE(self):
        path = urlparse(self.path).path
        m = _INTUITION_ENTRY_RE.match(path)
        if not m:
            self.send_error(404)
            return
        try:
            from qiso.intuition import delete_entry
            if not delete_entry(m.group(1)):
                self._send(json.dumps({'ok': False, 'error': 'entry not found'}).encode(), 'application/json', 404)
                return
            self._send(json.dumps({'ok': True, 'deleted': m.group(1)}).encode(), 'application/json')
        except Exception:
            logging.exception('Human Intuition grade handler failed')
            self.send_error(503, 'Human Intuition unavailable')

    def do_POST(self):
        path = urlparse(self.path).path
        payload = self._read_json_body()

        if path == '/api/voice':
            res = route_voice_command(str(payload.get('command') or payload.get('q') or ''))
            self._send(json.dumps(res).encode(), 'application/json')
            return

        if path == '/api/alerts/dismiss':
            aid = str(payload.get('id') or 'all')
            res = dismiss_alert(aid, path=DEFAULT_ALERTS_PATH)
            self._send(json.dumps({'dismissed': bool(res), 'id': aid}).encode(), 'application/json')
            return

        if path == '/api/parlay':
            legs = payload.get('legs') or []
            stake = float(payload.get('stake', 100.0))
            res = build_parlay(legs, stake=stake)
            self._send(json.dumps(res).encode(), 'application/json')
            return

        if path == '/api/share-card':
            meta = generate_share_card(
                game=str(payload.get('game', 'Matchup')),
                league=str(payload.get('league', 'NFL')),
                call=str(payload.get('call', 'Pick')),
                confidence=str(payload.get('confidence', 'Tier A')),
                output_dir=DEFAULT_CARDS_DIR,
            )
            self._send(json.dumps(meta).encode(), 'application/json')
            return

        if path == '/api/loop':
            sid = str(payload.get('session_id') or 'default')
            if sid not in _LOOP_SESSIONS and PredictionLoop is not None:
                slate = payload.get('slate')
                if slate is None:
                    slate = [
                        {
                            'event_id': str(r.get('event_id', '')),
                            'league': str(r.get('sport', '')).upper(),
                            'away': str(r.get('away', '')),
                            'home': str(r.get('home', '')),
                            'game': f"{r.get('away', '')} @ {r.get('home', '')}",
                            'pick': str(r.get('pick', '')),
                            'confidence': 'Tier A' if float(r.get('pick_prob') or 0) >= 0.72 else 'Tier B',
                            'model_prob': r.get('pick_prob'),
                            'market_prob': r.get('market_novig_pick'),
                            'odds': r.get('market_ml_home') if r.get('pick') == r.get('home') else r.get('market_ml_away'),
                            'reason': 'model edge on recent form and ratings',
                            **_spread_json(r),
                        }
                        for r in _load_latest_picks()
                    ]
                _LOOP_SESSIONS[sid] = PredictionLoop(slate)
            res = _LOOP_SESSIONS[sid].handle_utterance(str(payload.get('utterance') or payload.get('command') or ''))
            self._send(json.dumps(res).encode(), 'application/json')
            return


        if path == '/api/intuition/combo':
            try:
                from qiso.intuition import combo_guardrail
                ids = payload.get('event_ids') if isinstance(payload, dict) else None
                res, err = combo_guardrail(ids)
                if err:
                    self._send(json.dumps({'ok': False, 'error': err}).encode(), 'application/json', 400)
                    return
                self._send(json.dumps(res, default=str).encode(), 'application/json')
            except Exception:
                logging.exception('Human Intuition handler failed')
                self.send_error(503, 'Human Intuition unavailable')
            return

        if path == '/api/intuition/auto-grade':
            try:
                from qiso.intuition import auto_grade
                self._send(json.dumps(auto_grade(), default=str).encode(), 'application/json')
            except Exception:
                logging.exception('Human Intuition handler failed')
                self.send_error(503, 'Human Intuition unavailable')
            return

        if path == '/api/intuition/import':
            try:
                from qiso.intuition import import_backup
                res, err = import_backup(payload if isinstance(payload, dict) else {})
                if err:
                    self._send(json.dumps({'ok': False, 'error': err}).encode(), 'application/json', 400)
                    return
                self._send(json.dumps(res, default=str).encode(), 'application/json')
            except Exception:
                logging.exception('Human Intuition handler failed')
                self.send_error(503, 'Human Intuition unavailable')
            return

        if path == '/api/intuition/log-picks':
            try:
                from qiso.intuition import log_top_picks
                ids = payload.get('event_ids') if isinstance(payload, dict) else None
                self._send(json.dumps(log_top_picks(ids), default=str).encode(), 'application/json')
            except Exception:
                logging.exception('Human Intuition handler failed')
                self.send_error(503, 'Human Intuition unavailable')
            return

        if path == '/api/intuition/card':
            try:
                from qiso.card_intuition import add as add_card_entry
                entry, err = add_card_entry(payload)
                if err:
                    self._send(json.dumps({'ok': False, 'error': err}).encode(), 'application/json', 400)
                    return
                self._send(json.dumps({'ok': True, 'entry': entry}, default=str).encode(), 'application/json', 201)
            except Exception:
                logging.exception('Human Intuition card handler failed')
                self._send(json.dumps({'ok': False, 'error': 'Human Intuition unavailable'}).encode(),
                           'application/json', 503)
            return

        if path == '/api/intuition':
            try:
                from qiso.intuition import add_entry, api_payload
                entry, err = add_entry(payload if isinstance(payload, dict) else {})
                if err:
                    self._send(json.dumps({'ok': False, 'error': err}).encode(), 'application/json', 400)
                    return
                self._send(json.dumps({'ok': True, 'entry': entry, 'summary': api_payload()['summary']}, default=str).encode(),
                           'application/json', 201)
            except Exception:
                logging.exception('Human Intuition handler failed')
                self.send_error(503, 'Human Intuition unavailable')
            return

        m = _INTUITION_GRADE_RE.match(path)
        if m:
            self._intuition_grade(m.group(1), payload)
            return

        if path == '/api/bet-log/record':
            try:
                from qiso.bet_log import record_settled_bet
                bet = payload.get('bet') if isinstance(payload.get('bet'), dict) else payload
                if not isinstance(bet, dict) or not bet:
                    self.send_error(400, 'Bet record required')
                    return
                self._send(json.dumps(record_settled_bet(bet)).encode(), 'application/json')
            except Exception:
                self.send_error(503, 'Bet log unavailable')
            return

        self.send_error(404)


def _auto_migrate_postgres_on_startup():
    """If DATABASE_URL is configured and Postgres tables are empty, seed idempotently from SQLite."""
    db_url = get_database_url()
    if not db_url:
        return None
    sqlite_path = Path(os.environ.get('QISO_LEDGER_PATH') or (ROOT / 'data/ledger/prospective.db'))
    if not sqlite_path.is_file():
        return None
    try:
        from migrate_ledger_to_postgres import migrate_sqlite_to_postgres
        return migrate_sqlite_to_postgres(sqlite_path=sqlite_path, database_url=db_url, only_if_empty=True)
    except Exception:
        return None


if __name__ == '__main__':
    import threading
    import subprocess
    import sys
    import time

    # NB-38 cold-start fix: bind the port and start serving FIRST. Nothing network-bound (Postgres
    # migration, ESPN live feeds, ScoresAndOdds splits) runs before the server accepts connections,
    # so Render health checks / first visitors never hit a 502 while boot refreshes run.
    server = ThreadingHTTPServer(('0.0.0.0', int(os.environ.get('PORT', '8000'))), Handler)
    server.daemon_threads = True

    STARTUP_DELAY = float(os.environ.get('QISO_STARTUP_DELAY', '8'))
    REFRESH_EVERY = float(os.environ.get('QISO_REFRESH_EVERY', '600'))

    def _run(cmd, timeout):
        try:
            subprocess.run(cmd, cwd=ROOT, check=True, timeout=timeout,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as exc:
            print('QISO background step failed ({}): {}'.format(' '.join(cmd), exc), flush=True)

    def refresh_live_feeds():
        time.sleep(STARTUP_DELAY)  # let the cold start serve health checks before any network work
        try:
            _auto_migrate_postgres_on_startup()
        except Exception as exc:
            print(f'QISO postgres migration skipped: {exc}', flush=True)
        while True:
            _run([sys.executable, str(ROOT / 'live_update.py'), '--days', '2'], timeout=180)
            # NB-38: live ticket/money splits + injury-adjusted projections, then re-render /daily.
            _run([sys.executable, str(ROOT / 'refresh_nb38.py')], timeout=180)
            time.sleep(REFRESH_EVERY)

    if os.environ.get('QISO_BACKGROUND_REFRESH', 'on').lower() not in ('off', '0', 'false'):
        threading.Thread(target=refresh_live_feeds, daemon=True, name='qiso-live-refresh').start()
        try:
            from qiso.sharp_totals import start_background
            start_background()
        except Exception as exc:
            print(f'Sharp Totals background start failed: {type(exc).__name__}', flush=True)
    server.serve_forever()

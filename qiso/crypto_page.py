"""Read-only /crypto page for the display-only crypto forecast tracker."""
import csv
import html
import math
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data' / 'crypto'
PT = ZoneInfo('America/Los_Angeles')
ASSETS = [('BTC', 'Bitcoin'), ('ETH', 'Ethereum'), ('XRP', 'XRP'), ('SOL', 'Solana')]
HORIZONS = [('1d', 'Daily (1d)'), ('7d', 'Weekly (7d)'), ('30d', 'Monthly (30d)')]
LABEL = 'Display-only research tracking — not betting/investment advice.'

CSS = """<style id="rcr-crypto-css">
.crypto-up{color:#7dffa8;font-weight:700}.crypto-down{color:#ff8a9c;font-weight:700}
.crypto-label{border-left:4px solid #f0b849;padding:8px 12px;background:rgba(240,184,73,.08);font-weight:700}
.crypto-sub{display:block;color:#a9c7d6;font-size:.78rem}
html[data-theme="light"] .crypto-up{color:#047857}html[data-theme="light"] .crypto-down{color:#b91c1c}
.tp-table.crypto-table td{white-space:nowrap}
</style>"""


def _e(v):
    return html.escape('' if v is None else str(v))


def _num(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _price(v):
    x = _num(v)
    if x is None:
        return '—'
    if abs(x) >= 1000:
        return '$' + format(x, ',.2f')
    return '$' + format(x, ',.4f')


def _pct(v):
    x = _num(v)
    return '—' if x is None else f'{x:.1%}'


def _brier(v):
    x = _num(v)
    return '—' if x is None else f'{x:.4f}'


def _time(v):
    try:
        d = datetime.fromisoformat(v)
        if d.tzinfo is None:
            return None
        return d
    except (TypeError, ValueError):
        return None


def _pt(v):
    d = _time(v)
    return d.astimezone(PT).strftime('%b %d, %Y %I:%M %p %Z') if d else (_e(v) or '—')


def _read(path):
    if not path.is_file():
        return []
    with path.open(newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def _stamp(r):
    d = _time(r.get('run_time_utc') or r.get('run_time_pt'))
    return d.timestamp() if d else float('-inf')


def latest_calls(rows):
    latest = {}
    for r in rows:
        key = (r.get('asset'), r.get('horizon'))
        if key not in latest or _stamp(r) >= _stamp(latest[key]):
            latest[key] = r
    return latest


def _table(headers, rows):
    head = ''.join(f'<th>{h}</th>' for h in headers)
    body = ''.join('<tr>' + ''.join(f'<td>{c}</td>' for c in row) + '</tr>' for row in rows)
    return f'<div class="tp-table-wrap"><table class="tp-table crypto-table"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def render_crypto_page(data_dir=DATA):
    from qiso import tools_pages as T
    data_dir = Path(data_dir)
    forecasts = _read(data_dir / 'forecasts.csv')
    records = _read(data_dir / 'record.csv')
    latest = latest_calls(forecasts)
    today = datetime.now(PT).date().isoformat()
    newest = max(forecasts, key=_stamp) if forecasts else None

    parts = [f'<div class="tp-panel"><div class="tp-note">ROCK CITY READ &middot; QISO</div>'
             f'<h1>Crypto Forecast Tracker</h1><p class="crypto-label">{LABEL}</p>']
    if newest:
        parts.append(f'<p class="tp-note">Latest run: {_pt(newest.get("run_time_pt"))}. '
                     'Spot prices are the prices recorded when each forecast was made, not live quotes.</p>')
    else:
        parts.append('<p>No crypto forecasts have been logged yet.</p>')
    parts.append('<p class="tp-note">A transparent baseline blending momentum and mean reversion. '
                 'Probability is the model\'s probability that the predicted direction is correct. '
                 'Target dates are UTC days; the closing time is also shown in Pacific time.</p></div>')

    hlabels = dict(HORIZONS)
    for asset, name in ASSETS:
        rows = []
        for h, hl in HORIZONS:
            r = latest.get((asset, h))
            if not r:
                rows.append([hl, 'No forecast logged', '—', '—', '—', '—', '—', '—'])
                continue
            direction = (r.get('direction') or '').lower()
            cls = 'crypto-up' if direction == 'up' else 'crypto-down' if direction == 'down' else ''
            run = _time(r.get('run_time_pt'))
            run_txt = _pt(r.get('run_time_pt'))
            if run and run.astimezone(PT).date().isoformat() != today:
                run_txt += '<span class="crypto-sub">Earlier day</span>'
            result = r.get('result')
            if result:
                actual = f'{_e(result)}<span class="crypto-sub">Actual {_price(r.get("actual_close"))}</span>'
            else:
                actual = 'pending'
            rows.append([
                hl,
                f'<span class="{cls}">{_e(direction.upper() or "—")}</span>',
                _pct(r.get('prob_direction')),
                _price(r.get('predicted_close')),
                f'{_price(r.get("range_low_1sd"))} – {_price(r.get("range_high_1sd"))}',
                _price(r.get('spot')),
                f'{_e(r.get("target_date_utc"))}<span class="crypto-sub">Closes {_pt(r.get("target_close_utc"))}</span>',
                f'{run_txt}<span class="crypto-sub">Result: {actual}</span>',
            ])
        title = f'{name} ({asset})' if name != asset else asset
        parts.append(f'<section class="tp-panel"><h2 style="margin-top:0">{title}</h2>'
                     + _table(['Horizon', 'Direction', 'Probability', 'Predicted price', '1-sd range',
                               'Spot at forecast', 'Target date (UTC)', 'Forecast made'], rows)
                     + '</section>')

    parts.append('<section class="tp-panel"><h2 style="margin-top:0">Graded Record</h2>'
                 '<p class="tp-note">W–L counts correct and incorrect directional calls. Pushes (unchanged prices) '
                 'are excluded. Brier score: lower is better; the coin-flip baseline is 0.2500.</p>')
    graded_total = sum(int(_num(r.get('graded')) or 0) for r in records if r.get('asset') != 'ALL')
    if records and graded_total == 0:
        parts.append('<p><strong>pending</strong> — no crypto forecasts have been graded yet.</p>')
    if not records:
        parts.append('<p><strong>pending</strong> — no graded record is available yet.</p>')
    else:
        idx = {(r.get('asset'), r.get('horizon')): r for r in records}
        keys = [(a, h) for a, _ in ASSETS for h, _ in HORIZONS]
        keys += [k for k in idx if k not in keys and k[0] != 'ALL']
        keys += [k for k in idx if k[0] == 'ALL']
        rows = []
        for a, h in keys:
            r = idx.get((a, h))
            hl = hlabels.get(h, 'All horizons' if h == 'ALL' else _e(h))
            al = 'All assets' if a == 'ALL' else _e(a)
            graded = int(_num(r.get('graded')) or 0) if r else 0
            if not r or graded == 0:
                pending = _e(r.get('pending')) if r else '—'
                rows.append([al, hl, '0', pending, 'pending', 'pending', 'pending'])
                continue
            wl = f'{_e(r.get("wins") or 0)}–{_e(r.get("losses") or 0)}'
            if int(_num(r.get('pushes')) or 0):
                wl += f'<span class="crypto-sub">{_e(r.get("pushes"))} push</span>'
            hit = _pct(r.get('hit_rate'))
            mb, bb = _brier(r.get('mean_brier')), _brier(r.get('mean_baseline_brier'))
            cmp = f'{mb} vs {bb}' if mb != '—' else '—'
            rows.append([al, hl, str(graded), _e(r.get('pending') or '0'), wl,
                         hit if hit != '—' else 'pending', cmp if cmp != '—' else 'pending'])
        parts.append(_table(['Asset', 'Horizon', 'Graded', 'Pending', 'W–L', 'Hit rate',
                             'Brier: model vs coin flip'], rows))
        updated = records[0].get('updated_at_pt')
        if updated:
            parts.append(f'<p class="tp-note">Record last updated: {_pt(updated)}.</p>')
    parts.append(f'<p class="tp-note">{LABEL}</p></section>')
    return T._shell('Crypto Forecast Tracker', '/crypto', ''.join(parts), extra_css=CSS)

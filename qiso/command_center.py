"""Rock City Read Command Center: read-only view over existing QISO data."""
from __future__ import annotations

import csv
import html
import json
import logging
import math
import re
import socket
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, unquote, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
PT = ZoneInfo('America/Los_Angeles')
SPORTS = ['NFL', 'NBA', 'NHL', 'CBB', 'CFB', 'SOCCER']
KALSHI_API = 'https://api.elections.kalshi.com/trade-api/v2/markets/'
TICKER_RE = re.compile(r'^[A-Z0-9][A-Z0-9_.-]{2,199}$')
CROSS = ('<svg class="inj-cross" viewBox="0 0 16 16" width="11" height="11" aria-hidden="true" focusable="false">'
         '<path d="M6 1.5h4v4.5h4.5v4H10v4.5H6V10H1.5V6H6z" fill="#ef4444"/></svg>')


def e(v):
    return html.escape('' if v is None else str(v), quote=True)


def num(v):
    try:
        if v is None or isinstance(v, bool) or str(v).strip() == '':
            return None
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def txt(v):
    if v is None:
        return ''
    s = str(v).strip()
    return '' if s.lower() in ('nan', 'none', 'null') else s


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {} if default is None else default


def read_csv(path):
    try:
        with Path(path).open(encoding='utf-8', newline='') as f:
            return list(csv.DictReader(f))
    except (OSError, csv.Error, UnicodeError):
        return []


def dic(v):
    return v if isinstance(v, dict) else {}


def parse_time(v):
    try:
        d = datetime.fromisoformat(str(v).replace('Z', '+00:00'))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def local_start(v):
    try:
        return datetime.strptime(str(v)[:16], '%Y-%m-%d %H:%M').replace(tzinfo=PT)
    except (TypeError, ValueError):
        return None


def time_label(v):
    d = v if isinstance(v, datetime) else parse_time(v)
    return d.astimezone(PT).strftime('%b %-d, %-I:%M %p PT') if d else 'unavailable'


def pct(v):
    return '—' if v is None else f'{v * 100:.1f}%'


def signed(v):
    if v is None:
        return '—'
    if v == 0:
        return '0'
    return f'{v:+g}'


def sport_name(v):
    s = txt(v).upper()
    return 'SOCCER' if s in ('EPL', 'MLS') else s


def record(w, l):
    n = w + l
    return {'w': w, 'l': l, 'n': n, 'pct': (100.0 * w / n) if n else None}


def wl(r):
    return f'<span class="win">{r["w"]:,}</span><span class="dash">–</span><span class="loss">{r["l"]:,}</span>'


def rpct(r):
    return '—' if not r or r.get('pct') is None else f'{r["pct"]:.1f}%'


def parse_kalshi_ticker(value):
    """Extract a market ticker without ever requesting a user-supplied URL."""
    s = str(value or '').strip()
    if not s or len(s) > 2048:
        raise ValueError('Paste a Kalshi market link or enter a market ticker.')
    if '://' not in s and re.match(r'^(?:[a-z0-9-]+\.)*kalshi\.com(?:/|$)', s, re.I):
        s = 'https://' + s
    if '://' in s:
        try:
            u = urlparse(s)
            host = (u.hostname or '').lower()
            port = u.port
        except ValueError:
            raise ValueError('Invalid Kalshi link.') from None
        if (u.scheme not in ('http', 'https') or not (host == 'kalshi.com' or host.endswith('.kalshi.com'))
                or u.username or u.password or port not in (None, 80, 443)):
            raise ValueError('Only Kalshi links or Kalshi market tickers are supported.')
        params = parse_qs(u.query)
        frag = u.fragment
        if '?' in frag:
            frag = frag.split('?', 1)[1]
        for k, vals in parse_qs(frag).items():
            params.setdefault(k, vals)
        for k, vals in params.items():
            if k.lower() in ('market_ticker', 'marketticker', 'ticker', 'op_market_ticker', 'market',
                             'selectedmarket', 'selected_market', 'mve_ticker', 'combomarketticker'):
                for v in vals:
                    t = v.strip().upper()
                    if TICKER_RE.fullmatch(t) and t.startswith('KX'):
                        return t
        parts = [unquote(p).strip().upper() for p in u.path.split('/') if p]
        candidates = [p for p in parts if p.startswith('KX') and TICKER_RE.fullmatch(p)]
        if frag and unquote(frag).upper().startswith('KX') and TICKER_RE.fullmatch(unquote(frag).upper()):
            candidates.append(unquote(frag).upper())
        if not candidates:
            raise ValueError('No market ticker found in that Kalshi link. Paste the full market ticker.')
        specific = [p for p in candidates if '-' in p]
        return (specific or candidates)[-1]
    t = s.upper()
    if not TICKER_RE.fullmatch(t):
        raise ValueError('Invalid Kalshi ticker or link.')
    return t


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _price(m, field):
    v = num(m.get(field + '_dollars'))
    if v is None:
        old = num(m.get(field))
        v = old / 100.0 if old is not None else None
    return v if v is not None and 0 <= v <= 1 else None


def fee_estimate(contracts, price):
    # Standard Kalshi taker fee, rounded up to the next cent.
    raw = 0.07 * contracts * price * (1.0 - price)
    return math.ceil(max(0.0, raw) * 100 - 1e-9) / 100.0


def kalshi_quote(qs):
    """Return (JSON payload, HTTP status). Read-only."""
    def arg(name):
        vals = qs.get(name) or ['']
        return str(vals[0]).strip()

    try:
        ticker = parse_kalshi_ticker(arg('ticker') or arg('url'))
        side = (arg('side') or 'yes').lower()
        if side not in ('yes', 'no'):
            raise ValueError('Side must be yes or no.')
        amounts = {}
        for name in ('cost', 'max_payout', 'probability'):
            raw = arg(name)
            if raw == '':
                amounts[name] = None
                continue
            v = num(raw)
            if v is None or v < 0 or v > 1e9:
                raise ValueError(f'Invalid {name}.')
            amounts[name] = v
        if amounts['max_payout'] is not None and amounts['max_payout'] <= 0:
            raise ValueError('Max payout must be greater than zero.')
        if amounts['probability'] is not None and amounts['probability'] > 100:
            raise ValueError('Probability must be between 0 and 100.')
    except ValueError as exc:
        return {'ok': False, 'error': str(exc)}, 400

    req = Request(KALSHI_API + quote(ticker, safe='-._'), method='GET',
                  headers={'Accept': 'application/json', 'User-Agent': 'RockCityRead/1.0'})
    try:
        with build_opener(_NoRedirect()).open(req, timeout=5) as resp:
            raw = resp.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError('Response too large')
        payload = json.loads(raw.decode('utf-8'))
        m = payload.get('market') if isinstance(payload, dict) else None
        if not isinstance(m, dict):
            raise ValueError('Missing market')
    except HTTPError as exc:
        if exc.code == 404:
            return {'ok': False, 'error': 'Kalshi market not found. Use the full market ticker, including its final suffix.'}, 404
        if exc.code == 429:
            return {'ok': False, 'error': 'Kalshi is rate limiting requests. Try again shortly.'}, 503
        return {'ok': False, 'error': 'Kalshi could not return a quote. Try again shortly.'}, 502
    except (TimeoutError, socket.timeout):
        return {'ok': False, 'error': 'Kalshi quote timed out. Try again.'}, 504
    except URLError as exc:
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            return {'ok': False, 'error': 'Kalshi quote timed out. Try again.'}, 504
        return {'ok': False, 'error': 'Kalshi is temporarily unreachable.'}, 502
    except Exception:
        return {'ok': False, 'error': 'Kalshi quote is temporarily unavailable.'}, 502

    bid = _price(m, side + '_bid')
    ask = _price(m, side + '_ask')
    last = _price(m, 'last_price')
    if side == 'no' and last is not None:
        last = 1.0 - last
    notional = num(m.get('notional_value_dollars')) or 1.0
    status = txt(m.get('status'))
    out = {
        'ok': True, 'ticker': txt(m.get('ticker')) or ticker, 'title': txt(m.get('title')) or txt(m.get('yes_sub_title')),
        'status': status, 'result': txt(m.get('result')), 'side': side,
        'bid': bid, 'bid_cents': round(bid * 100, 4) if bid is not None else None,
        'ask': ask, 'ask_cents': round(ask * 100, 4) if ask is not None else None,
        'last_price': last, 'last_price_cents': round(last * 100, 4) if last is not None else None,
        'has_bid': bool(bid is not None and bid > 0),
        'notional_value': notional,
        'fetched_at_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'fee_note': 'Estimated standard Kalshi taker fee: 0.07 × contracts × price × (1 − price), rounded up to a cent. Actual fees may vary.',
    }
    market_prob, source = None, ''
    if bid is not None and ask is not None and bid > 0 and 0 < ask < 1 and ask >= bid:
        market_prob, source = (bid + ask) / 2, 'Kalshi bid/ask midpoint'
    elif bid is not None and bid > 0:
        market_prob, source = bid, 'Kalshi bid'
    elif last is not None:
        market_prob, source = last, 'Kalshi last traded price'
    out['market_probability'] = market_prob
    out['market_probability_source'] = source

    payout, cost = amounts['max_payout'], amounts['cost']
    if payout is not None:
        contracts = payout / notional
        gross = contracts * bid if bid is not None else None
        fee = fee_estimate(contracts, bid) if bid is not None and bid > 0 else None
        net = max(0.0, gross - fee) if gross is not None and fee is not None else None
        prob = amounts['probability'] / 100 if amounts['probability'] is not None else market_prob
        ev = payout * prob if prob is not None else None
        out['position'] = {
            'contracts': contracts, 'cost': cost, 'max_payout': payout,
            'gross_value': round(gross, 2) if gross is not None else None,
            'estimated_fee': fee,
            'estimated_net_cashout': round(net, 2) if net is not None else None,
            'expected_value': round(ev, 2) if ev is not None else None,
            'expected_profit': round(ev - cost, 2) if ev is not None and cost is not None else None,
        }
    return out, 200


def collect(daily=None, live=None, now=None, root=None):
    root = Path(root or ROOT)
    daily = Path(daily or root / 'reports/daily')
    live = Path(live or root / 'data/live')
    now = (now or datetime.now(PT)).astimezone(PT)
    today = now.date().isoformat()
    picks_dir = daily / 'picks'
    files = sorted(p for p in picks_dir.glob('picks-*.csv') if re.fullmatch(r'picks-\d{4}-\d{2}-\d{2}\.csv', p.name))
    eligible = [p for p in files if p.stem[6:] <= today]
    board_path = eligible[-1] if eligible else None
    board_day = board_path.stem[6:] if board_path else ''
    rows = read_csv(board_path) if board_path else []

    ledger = dic(read_json(root / 'data/record_ledger.json'))
    overall = None
    by_sport = {}
    ov = dic(ledger.get('overall'))
    if num(ov.get('w')) is not None and num(ov.get('l')) is not None:
        overall = record(int(num(ov['w'])), int(num(ov['l'])))
        if num(ov.get('pct')) is not None:
            overall['pct'] = num(ov['pct'])
    for r in ledger.get('records') or []:
        if not isinstance(r, dict):
            continue
        sp = sport_name(r.get('sport'))
        res = txt(r.get('result')).lower()
        if res not in ('win', 'loss'):
            continue
        c = by_sport.setdefault(sp, {'w': 0, 'l': 0})
        c['w' if res == 'win' else 'l'] += 1
    by_sport = {sp: record(c['w'], c['l']) for sp, c in by_sport.items()}

    from qiso import intuition
    intuition_data = None
    try:
        p = intuition.log_path()
        if p.is_file():
            doc = json.loads(p.read_text(encoding='utf-8'))
            entries = doc.get('entries') if isinstance(doc, dict) else doc
            if isinstance(entries, list):
                intuition_data = intuition.summary([x for x in entries if isinstance(x, dict)])
    except (OSError, ValueError, TypeError):
        pass

    live_status = dic(read_json(live / 'live_status.json'))
    states = {}
    for g in live_status.get('games') or []:
        if isinstance(g, dict):
            states[(sport_name(g.get('sport')), txt(g.get('event_id')))] = g
    feeds = dic(read_json(live / 'feeds_status.json'))
    splits = dic(dic(read_json(root / 'data/public_splits.json')).get('live_splits'))
    split_games = [g for g in (splits.get('games') or []) if isinstance(g, dict)]
    snapshots = dic(dic(read_json(root / 'data/opening_line_snapshots.json')).get('games'))

    from qiso import sharp_splits as ss
    from qiso.phase1_rules import load_v2_map, benched_segments, is_benched, row_edge_pts, MIN_EDGE_PTS
    v2_map = load_v2_map(board_day, daily / 'picks') if board_day else {}
    benched_map = benched_segments(root)
    games, today_all, seen = [], [], set()
    live_now = []
    other_days = 0
    for r in rows:
        sp = sport_name(r.get('sport'))
        eid = txt(r.get('event_id'))
        key = (sp, eid)
        if key in seen:
            continue
        seen.add(key)
        start = local_start(r.get('start_pt'))
        st = states.get(key, {})
        if not start and st:
            d = parse_time(st.get('start_utc'))
            start = d.astimezone(PT) if d else None
        state = txt(st.get('state') or r.get('game_state')).lower()
        status = txt(st.get('status')).upper()
        finished = (state in ('post', 'final', 'finished', 'completed', 'canceled', 'cancelled')
                    or bool(st.get('completed')) or status in ('STATUS_CANCELED', 'STATUS_POSTPONED'))
        active = not finished and txt(r.get('sport_status') or 'active').lower() == 'active'
        if not start or start.date().isoformat() != today:
            if active and start and start.date().isoformat() > today:
                other_days += 1
            continue
        today_all.append(r)
        if state == 'in' or status in ('STATUS_IN_PROGRESS', 'STATUS_HALFTIME', 'STATUS_END_PERIOD'):
            live_now.append(sp)
        if not active:
            continue

        from qiso.spread_display import spread_fields
        spread_info = spread_fields(r)
        raw_prob = num(r.get('pick_prob'))
        if raw_prob is not None and not 0 <= raw_prob <= 1:
            raw_prob = None
        v2_row = v2_map.get((sp.upper(), eid), {})
        v2_pick = txt(v2_row.get('v2_pick'))
        v2_prob = num(v2_row.get('v2_pick_prob'))
        if v2_prob is not None and not 0 <= v2_prob <= 1:
            v2_prob = None
        raw_pick = txt(r.get('pick'))
        headline_pick = v2_pick or raw_pick
        prob = v2_prob if (v2_pick and v2_prob is not None) else raw_prob
        from qiso.market_disagree import warning as market_warning
        md_flag, md_reason = market_warning(r)
        b_flag, b_info = is_benched(sp, 'winner', benched_map)
        edge_pts = row_edge_pts(r)
        if md_flag:
            # Display the same current-probability warning as the daily file.
            from qiso.market_disagree import evaluate as evaluate_market
            if 'raw_pick_prob' in r:
                md_flag, md_reason = evaluate_market(r)
        strict_edge = (edge_pts is not None and edge_pts >= MIN_EDGE_PTS - 1e-9 and not md_flag and not b_flag)
        g = {
            'market_disagree_flag': md_flag, 'market_disagree_reason': md_reason,
            'benched_flag': b_flag, 'benched_label': b_info['label'] if b_info else '',
            'raw_pick': raw_pick, 'raw_prob': raw_prob, 'has_v2': bool(v2_pick),
            'sport': sp, 'id': eid, 'away': txt(r.get('away')), 'home': txt(r.get('home')),
            'pick': headline_pick, 'prob': prob, 'start': start, 'state': state,
            'detail': txt(st.get('detail') or r.get('game_detail')),
            'lined': any(num(r.get(k)) is not None for k in ('market_ml_home', 'market_ml_away', 'market_home_spread', 'market_total')),
            'edge': (edge_pts / 100.0) if edge_pts is not None else num(r.get('model_minus_novig')),
            'edge_passed': strict_edge,
            'splits': [], 'signals': [], 'aligned': False, 'moves': [], 'move_size': 0.0,
            'inj_delta': num(r.get('inj_spread_delta')), 'inj_note': txt(r.get('inj_note')),
            'injury_flags': txt(r.get('injury_flags')), 'key_player_out': txt(r.get('key_player_out')).lower() == 'true',
            **spread_info,
        }
        try:
            m = ss.match_game(sp.lower(), g['away'], g['home'], start.astimezone(timezone.utc).isoformat(), split_games)
        except Exception:
            m = None
        if m:
            for mk in ('spread', 'moneyline', 'total'):
                md = dic(dic(m.get('markets')).get(mk))
                if not md.get('available'):
                    continue
                for side in ('a', 'b'):
                    money, tickets = num(md.get('money_' + side)), num(md.get('tickets_' + side))
                    if money is None or tickets is None:
                        continue
                    label = txt(md.get('side_' + side))
                    if mk == 'total':
                        label = re.sub(r'\s*\(([ou])(\d)', r' (\2', label)
                    g['splits'].append({'market': mk, 'side': side, 'label': label, 'money': money,
                                        'tickets': tickets, 'gap': money - tickets})
            try:
                g['signals'] = ss.sharp_signals(m)
            except Exception:
                g['signals'] = []
            pick_side = 'b' if g['pick'] == g['home'] else 'a' if g['pick'] == g['away'] else None
            g['aligned'] = any(s['market'] in ('spread', 'moneyline') and s['side'] == pick_side for s in g['signals'])

        snap = dic(snapshots.get(f'{sp.lower()}:{eid}'))
        if snap:
            # Snapshots are stored in home-team orientation.
            same = (not snap.get('home_name') or txt(snap.get('home_name')) == g['home'])
            if same:
                for title, op, latest, cur, odds in (
                    ('Home spread', 'opener_market_spread', 'latest_market_spread', 'market_home_spread', False),
                    ('Home ML', 'opener_ml_home', 'latest_ml_home', 'market_ml_home', True),
                    ('Total', 'opener_market_total', 'latest_market_total', 'market_total', False),
                ):
                    a, b = num(snap.get(op)), num(snap.get(latest))
                    board_t, snap_t = parse_time(r.get('market_observed_utc')), parse_time(snap.get('latest_seen_utc'))
                    current = num(r.get(cur))
                    if current is not None and (b is None or (board_t and (not snap_t or board_t >= snap_t))):
                        b = current
                    if a is not None and b is not None and a != b:
                        fmt = signed if title != 'Total' else (lambda x: f'{x:g}')
                        g['moves'].append(f'{title}: {fmt(a)} → {fmt(b)}')
                        if title == 'Home spread':
                            g['move_size'] = abs(b - a)
        games.append(g)

    injuries = {}
    try:
        from qiso import injury_report
        injuries = dic(injury_report.build_report(picks_dir=picks_dir, inj_dir=live / 'injuries'))
    except Exception:
        logging.getLogger(__name__).exception('Command Center injury data unavailable')

    return {
        'now': now, 'today': today, 'board_day': board_day, 'board_available': board_path is not None,
        'games': games, 'today_all': today_all, 'live_now': live_now, 'other_days': other_days,
        'overall': overall, 'by_sport': by_sport, 'ledger': ledger, 'intuition': intuition_data,
        'feeds': feeds, 'splits': splits, 'injuries': injuries,
    }


def badge(sp):
    return f'<span class="sport">{e(sp)}</span>'


def matchup(g):
    return f'{e(g["away"])} <span class="at">@</span> {e(g["home"])}'


def game_html(g):
    p = g['prob']
    when = 'LIVE · ' + e(g['detail']) if g['state'] == 'in' else e(g['start'].strftime('%-I:%M %p PT'))
    bar = ''
    if p is not None:
        cls = 'high' if p >= .72 else 'mid'
        bar = f'<div class="bar" role="img" aria-label="Win probability {pct(p)}"><i class="{cls}" style="width:{p*100:.2f}%"></i></div>'
    details = []
    if g['splits']:
        # Prefer a sharp signal, then the spread for the picked side.
        pick_side = 'b' if g['pick'] == g['home'] else 'a' if g['pick'] == g['away'] else None
        sharp = [s for s in g['splits'] if s['gap'] >= 15]
        preferred = [s for s in sharp if s['side'] == pick_side and s['market'] != 'total']
        chosen = sorted(preferred or sharp, key=lambda s: -s['gap'])[:1]
        if not chosen:
            chosen = [s for s in g['splits'] if s['market'] == 'spread' and s['side'] == pick_side][:1]
        if not chosen:
            chosen = g['splits'][:1]
        s = chosen[0]
        details.append(f'<div class="detail"><span class="detail-label">{e(s["market"].upper())} SPLIT</span>'
                       f'<strong>{e(s["label"])}</strong> · <b class="gold">{s["money"]:g}%</b> money / '
                       f'<b>{s["tickets"]:g}%</b> tickets</div>')
    if g['moves']:
        details.append('<div class="detail"><span class="detail-label">LINE MOVE</span>' +
                       ' <span class="sep">·</span> '.join(e(x) for x in g['moves']) + '</div>')
    from qiso.spread_display import spread_badge_html
    details.append(f'<div class="detail spread-detail"><span class="detail-label">SPREAD</span>'
                   f'<strong>{e(g.get("pick_spread_label") or "—")}</strong> '
                   f'{spread_badge_html(g)}</div>')
    if g.get('market_disagree_flag'):
        from qiso.market_disagree import warning_html
        details.append(warning_html(g.get('market_disagree_reason') or ''))
    if g.get('benched_flag'):
        from qiso.phase1_rules import _benched_badge_html
        details.append(_benched_badge_html(g.get('benched_label') or ''))
    raw_note = ''
    if g.get('has_v2'):
        rp = pct(g.get('raw_prob'))
        if g.get('raw_pick') and g.get('raw_pick') != g.get('pick'):
            raw_note = f'<div class="v2-raw-note" style="font-size:.76rem;color:#94a3b8;margin-top:2px">Raw QISO: {e(g["raw_pick"])} ({rp})</div>'
        else:
            raw_note = f'<div class="v2-raw-note" style="font-size:.76rem;color:#94a3b8;margin-top:2px">Raw QISO: {rp}</div>'
    tag = '<span class="signal-tag">SHARP ALIGNED</span>' if g['aligned'] else ''
    pick_lbl = 'QISO v2 pick:' if g.get('has_v2') else 'QISO pick:'
    return (f'<article class="game"><div class="game-meta">{badge(g["sport"])}<span>{when}</span>{tag}</div>'
            f'<div class="game-main"><div class="game-info"><h3>{matchup(g)}</h3>'
            f'<div class="pick">{pick_lbl} <strong>{e(g["pick"]) or "—"}</strong>{raw_note}</div></div>'
            f'<div class="prob"><strong>{pct(p)}</strong><small>WIN PROB.</small></div></div>'
            f'{bar}<div class="details">{"".join(details)}</div></article>')


EMBLEM = '''<svg class="emblem" viewBox="0 0 80 88" role="img" aria-label="Crowned R">
<defs><linearGradient id="cc-gold" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff1bd"/><stop offset=".28" stop-color="#d4af37"/><stop offset=".52" stop-color="#8c681c"/><stop offset=".76" stop-color="#f6dc8b"/><stop offset="1" stop-color="#b58b2b"/></linearGradient></defs>
<path d="M15 23 10 5l17 10L40 1l13 14L70 5l-5 18z" fill="url(#cc-gold)"/><path d="M16 27h48v4H16z" fill="url(#cc-gold)"/>
<path d="M12 36h34c17 0 25 7 25 17 0 9-6 15-16 17l18 16H54L38 70H29v16H12zm17 12v11h16c7 0 10-2 10-5.5S52 48 45 48z" fill="url(#cc-gold)" fill-rule="evenodd"/>
</svg>'''


def render(daily=None, live=None, now=None, root=None):
    from qiso.command_center_view import CSS, JS
    d = collect(daily=daily, live=live, now=now, root=root)
    games = d['games']
    overall = d['overall']
    lined = [g for g in games if g['lined'] and g['prob'] is not None]
    top = sorted(lined, key=lambda g: -g['prob'])
    aligned = [g for g in games if g['aligned']]
    sharp_games = [g for g in games if g['signals']]

    def hero_rank(g):
        gap = max([s['gap'] for s in g['signals']] or [0])
        return (not g['aligned'], not bool(g['signals']), -g['move_size'], -gap, -(g['prob'] or 0))

    hero = sorted(games, key=hero_rank)[:8]
    # Prefer market-tested games unless there are none.
    if lined:
        hero = sorted([g for g in games if g['lined']], key=hero_rank)[:8]

    def kpi(label, value, sub, href):
        return f'<a class="panel kpi" href="{href}"><span class="kpi-label">{label}</span><div class="kpi-value">{value}</div><div class="kpi-sub">{sub}</div></a>'

    kpis = []
    if overall:
        first_d = d["ledger"].get("first") or "2026-11-28"
        last_d = d["ledger"].get("last") or "—"
        kpis.append(kpi('OFFICIAL QISO RECORD', f'{overall["w"]:,}–{overall["l"]:,} <em>({rpct(overall)})</em>',
                        f'Pre-game frozen straight-up winners ({overall["n"]:,} games) · {e(first_d)} to {e(last_d)} · other logs separate', '/record'))
    else:
        kpis.append(kpi('OFFICIAL QISO RECORD', '—', 'Record data unavailable', '/record'))
    if d['board_available']:
        live_n = sum(g['state'] == 'in' for g in games)
        kpis.append(kpi("TODAY'S ACTIVE SLATE", f'{len(games):,}',
                        f'{live_n:,} in progress · {len(lined):,} with market lines · {d["other_days"]:,} later games on board', '/daily'))
    else:
        kpis.append(kpi("TODAY'S ACTIVE SLATE", '—', 'Daily board unavailable', '/daily'))
    hi = d['intuition']
    if hi is not None:
        rec = hi['record']
        kpis.append(kpi("PETER'S OWN SLIPS (SEPARATE LOG)", f'{rec["win"]:,}–{rec["loss"]:,} <em>({hi["logged"]:,} slips)</em>',
                        f'Human Intuition · tracked separately from Official QISO Record · {hi["pending"]:,} pending', '/intuition'))
    else:
        kpis.append(kpi('HUMAN INTUITION', '—', 'Intuition log unavailable', '/intuition'))
    if d['board_available'] and d['splits']:
        kpis.append(kpi('TOP SHARP CONSENSUS', f'{len(aligned):,} <em>aligned</em>',
                        f'{len(sharp_games):,} active games with sharp splits · money exceeds tickets by ≥15 pts', '/daily?sport=SHARP'))
    elif top:
        g = top[0]
        kpis.append(kpi('TOP QISO SIGNAL', pct(g['prob']), f'{e(g["pick"])} · sharp splits unavailable', '/daily'))
    else:
        kpis.append(kpi('TOP SHARP CONSENSUS', '—', 'No current signal data', '/daily'))

    inj = d['injuries']
    active_keys = {(g['sport'], g['id']) for g in games}
    inj_games = [g for g in inj.get('games') or []
                 if (sport_name(g.get('sport')), txt(g.get('event_id'))) in active_keys]

    alerts = []

    def alert(kind, title, body, href, priority=5):
        alerts.append((priority, f'<a class="alert {kind}" href="{href}"><span class="alert-type">{title}</span><span class="alert-body">{body}</span></a>'))

    if not d['board_available']:
        alert('warn', 'BOARD UNAVAILABLE', 'No daily picks file is available.', '/daily', 0)
    elif d['board_day'] != d['today']:
        alert('warn', 'STALE BOARD', f'Latest picks file is from {e(d["board_day"])}. Showing only games scheduled for today.', '/daily', 0)

    def stale(ts, hours):
        t = parse_time(ts)
        return t is not None and (d['now'] - t).total_seconds() > hours * 3600

    feeds = d['feeds']
    if not feeds:
        alert('warn', 'FEED STATUS', 'Live feed status is not available yet.', '/daily', 1)
    elif stale(feeds.get('observed_utc'), 2):
        alert('warn', 'STALE LIVE FEED', f'Last observed {e(time_label(feeds.get("observed_utc")))}.', '/daily', 1)
    if not d['splits']:
        alert('warn', 'SHARP SPLITS', 'Sharp split data is unavailable.', '/daily', 1)
    elif stale(d['splits'].get('fetched_at_utc'), 2):
        alert('warn', 'STALE SHARP SPLITS', f'Last fetched {e(time_label(d["splits"].get("fetched_at_utc")))}.', '/daily', 1)

    feed_issues = []
    for sp, fs in dic(feeds.get('feeds')).items():
        for name, val in dic(fs).items():
            v = txt(val)
            low = v.lower()
            if name == 'the_odds_api' and low.startswith('skipped'):
                continue
            if low and not low.startswith('ok') and 'not published' not in low:
                feed_issues.append(f'{sp.upper()} {name.replace("_", " ")}: {v}')
    for sp, val in dic(d['splits'].get('status')).items():
        if txt(val).lower().startswith('failed'):
            feed_issues.append(f'{sp.upper()} splits: {val}')
    for sp, cov in dic(inj.get('coverage')).items():
        cov = dic(cov)
        if not cov.get('live') and any(g['sport'] == sp.upper() for g in games):
            feed_issues.append(f'{sp.upper()} injuries: {txt(cov.get("note")) or "unavailable"}')
    if feed_issues:
        alert('warn', 'FEED COVERAGE', '<br>'.join(e(x) for x in dict.fromkeys(feed_issues)), '/injuries', 2)
    odds = [dic(fs).get('the_odds_api') for fs in dic(feeds.get('feeds')).values()]
    if odds and all(txt(v).lower().startswith('skipped') for v in odds):
        alert('info', 'ODDS SOURCE', 'The Odds API is not configured; the board uses fallback market lines.', '/daily', 6)

    edges = sorted([g for g in lined if g['edge_passed'] and g['edge'] is not None and g['edge'] > 0],
                   key=lambda g: -g['edge'])
    for g in edges[:3]:
        alert('good', 'QISO EDGE', f'<strong>{e(g["pick"])}</strong> · {pct(g["prob"])} win probability · '
              f'+{g["edge"]*100:.1f} pts vs. no-vig market<br><span class="muted">{matchup(g)}</span>', '/daily', 3)

    impacted = sorted([g for g in inj_games if g.get('high_impact')],
                      key=lambda g: (-abs(num(g.get('inj_delta')) or 0), -(num(g.get('outs')) or 0)))
    for g in impacted[:4]:
        delta = num(g.get('inj_delta'))
        adj = f' · spread adjustment {signed(round(delta, 2))} pts' if delta is not None else ''
        alert('injury', f'{CROSS} INJURY IMPACT · {e(sport_name(g.get("sport")))}',
              f'<strong>{matchup(g)}</strong><br>{int(g.get("outs") or 0)} out{adj}', '/injuries', 4)
    alerts.sort(key=lambda x: x[0])
    alerts_html = ''.join(a for _, a in alerts) or '<p class="empty">No alerts in the current data.</p>'

    prob_rows = []
    for g in top[:6]:
        p = g['prob']
        prob_rows.append(f'<div class="prob-row"><div class="prob-line">{badge(g["sport"])}<strong>{e(g["pick"])}</strong>'
                         f'<span class="win">{pct(p)}</span></div>'
                         f'<div class="dual" role="img" aria-label="{pct(p)} win, {pct(1-p)} not win"><i style="width:{p*100:.2f}%"></i></div>'
                         f'<div class="prob-foot"><span>{matchup(g)}</span><span class="loss">{pct(1-p)} not win</span></div></div>')

    # Show individual injury items, rotating across today's most affected games.
    injury_items = []
    sorted_inj = sorted(inj_games, key=lambda g: (-(num(g.get('outs')) or 0), -abs(num(g.get('inj_delta')) or 0)))
    seen_players = set()
    for round_i in range(3):
        for g in sorted_inj:
            candidates = []
            for side in ('away', 'home'):
                for pl in g.get(side + '_players') or []:
                    candidates.append((g.get(side), pl))
            candidates.sort(key=lambda x: (x[1].get('cls') != 'out',
                                           txt(x[1].get('position')).upper() not in ('QB', 'G', 'PG', 'C')))
            if round_i >= len(candidates):
                continue
            team, pl = candidates[round_i]
            key = (g.get('sport'), team, pl.get('player'))
            if key in seen_players:
                continue
            seen_players.add(key)
            pos = txt(pl.get('position'))
            injury_items.append(
                f'<li><div><strong>{e(pl.get("player"))}</strong>{(" <span class=muted>" + e(pos) + "</span>") if pos else ""}'
                f'<small>{e(sport_name(g.get("sport")))} · {e(team)}</small></div>'
                f'<span class="inj-status">{e(pl.get("status"))}</span></li>')
            if len(injury_items) >= 7:
                break
        if len(injury_items) >= 7:
            break

    if overall and overall['n']:
        ring_pct = overall['pct'] or 0
        ring = (f'<svg class="donut" viewBox="0 0 120 120" role="img" aria-label="Overall win rate {rpct(overall)}">'
                '<circle cx="60" cy="60" r="49" fill="none" stroke="#ef4444" stroke-width="11"/>'
                f'<circle cx="60" cy="60" r="49" fill="none" stroke="#22c55e" stroke-width="11" pathLength="100" '
                f'stroke-dasharray="{ring_pct:.3f} {100-ring_pct:.3f}" transform="rotate(-90 60 60)"/>'
                f'<text x="60" y="60" text-anchor="middle" class="donut-value">{rpct(overall)}</text>'
                '<text x="60" y="76" text-anchor="middle" class="donut-label">WIN RATE</text></svg>')
        ring_block = f'<div class="ring-block">{ring}<div><div class="big-record">{wl(overall)}</div><p class="muted">{overall["n"]:,} settled straight-up picks</p><p class="legend"><span class="win">● Wins</span> <span class="loss">● Losses</span></p></div></div>'
    else:
        ring_block = '<p class="empty">Record data unavailable.</p>'

    breakdown = []
    for sp in ['CBB', 'CFB', 'NFL', 'NBA', 'NHL', 'SOCCER']:
        r = d['by_sport'].get(sp)
        if r:
            breakdown.append(f'<div class="sport-record">{badge(sp)}<span class="wl">{wl(r)}</span>'
                             f'<div class="dual"><i style="width:{r["pct"]:.2f}%"></i></div><b>{rpct(r)}</b></div>')
        else:
            breakdown.append(f'<div class="sport-record">{badge(sp)}<span class="muted">No settled record</span><span></span><b>—</b></div>')

    counts = Counter(g['sport'] for g in games)
    day_counts = Counter(sport_name(r.get('sport')) for r in d.get('today_all') or [])
    live_counts = Counter(d.get('live_now') or [])
    ticker = []
    for sp in SPORTS:
        r = d['by_sport'].get(sp)
        rec_txt = f'{rpct(r)} wins' if r else 'Record unavailable'
        if not d['board_available']:
            count_txt = 'Slate unavailable'
        else:
            n_today, n_live, n_left = day_counts[sp], live_counts[sp], counts[sp]
            if not n_today:
                count_txt = 'No games today'
            elif n_live:
                count_txt = f'{n_live} live now · {n_today} today'
            elif n_left:
                count_txt = f'{n_left} upcoming · {n_today} today'
            else:
                count_txt = f'{n_today} today · all final'
        href = '/daily?sport=' + ('EPL' if sp == 'SOCCER' else sp)
        ticker.append(f'<a href="{href}">{badge(sp)}<strong>{rec_txt}</strong><span>{count_txt}</span></a>')

    nav_items = [
        ('/', 'Command Center', 'active'),
        ('/daily', 'Daily Slate', ''),
        ('/pros-picks', 'PROS PICKS', 'pros-glow'),
        ('/injuries', CROSS + 'INJURY REPORT', 'inj-tab'),
        ('/intuition', 'HUMAN INTUITION', ''),
        ('/kalshi-benchmark', 'KALSHI MARKETS', ''),
        ('/record', '<span class="win">W</span> / <span class="loss">L</span> RECORD', 'wl-tab'),
        ('/opening-lines', 'OPENING LINES', ''),
    ]
    nav = ''.join(f'<a class="nav-link {cls}" href="{href}"' + (' aria-current="page"' if href == '/' else '') + f'>{label}</a>'
                  for href, label, cls in nav_items)
    more = ''.join(f'<a href="{h}">{label}</a>' for h, label in [
        ('/daily/report', 'Full Model Report'), ('/versus', 'Human vs Model'), ('/simulator', 'Simulator'),
        ('/bankroll', 'Bankroll'), ('/lab', 'Lab'), ('/history', 'History'), ('/crypto', 'Crypto'), ('/classic', 'Classic Home')])

    from qiso.branding import FONT_LINKS
    hero_html = ''.join(game_html(g) for g in hero) or '<p class="empty">No active games with market lines for today. <a href="/daily">Open the Daily Slate</a>.</p>'
    injury_html = ('<ul class="injuries">' + ''.join(injury_items) + '</ul>') if injury_items else "<p class=\"empty\">No injury items available for today's active games.</p>"
    splits_time = d['splits'].get('fetched_at_utc')
    doc = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#07080b"><meta name="rcr-view" content="command-center">
<title>Rock City Read · Powered by QISO</title>{FONT_LINKS}
<style id="rcr-nb39-css">{CSS}</style></head>
<body id="command-center"><div class="shell">
<header class="header">
<a class="brand" href="/" aria-label="Rock City Read home">{EMBLEM}<div><h1 class="wordmark"><span class="wm-rock">ROCK CITY</span> <span class="wm-read">READ</span></h1><div class="powered">POWERED BY QISO</div></div></a>
<div class="header-right"><span class="tagline">THE FUTURE OF PREDICTIVE INTELLIGENCE</span><a class="rcr-corner-chip" href="/" aria-label="Rock City Read home" title="Rock City Read"><img src="/static/rcr-bronze-logo.jpg" alt="RCR Rock City Read" width="1500" height="858" decoding="async"></a></div>
</header>
<nav class="topbar" aria-label="Main navigation"><div class="nav-links">{nav}</div></nav>
<div class="subnav"><div class="more">{more}</div><span class="date">{e(d["now"].strftime("%A, %B %-d, %Y"))} · PT</span></div>
<main>
<section class="kpis" aria-label="Key performance indicators">{''.join(kpis)}</section>
<div class="main-grid">
<section class="panel hero"><div class="panel-head"><div><span class="eyebrow">QISO MARKET INTELLIGENCE</span><h2>LIVE SHARP LINE MOVES &amp; TOP SIGNALS</h2></div><a class="panel-link" href="/daily">Full slate →</a></div>
<p class="panel-note">Today's active games with market lines. Splits: {e(time_label(splits_time))}. Line moves compare recorded opening and current lines.</p>
<div class="games">{hero_html}</div></section>
<aside class="rail">
<section class="panel"><div class="panel-head"><h2>QISO AI SIGNALS &amp; ALERTS</h2></div><div class="alerts">{alerts_html}</div></section>
<section class="panel" id="kalshi-tracker"><div class="panel-head"><div><span class="eyebrow">READ-ONLY MARKET QUOTE</span><h2>LIVE KALSHI SLIP TRACKER</h2></div></div>
<form id="kalshi-form" autocomplete="off">
<label for="k-ticker">Kalshi combo link or ticker</label>
<input id="k-ticker" name="ticker" type="text" required maxlength="2048" placeholder="Paste Kalshi link or market ticker" spellcheck="false" autocapitalize="none">
<div class="form-grid">
<div><label for="k-cost">Cost ($, optional)</label><input id="k-cost" type="number" inputmode="decimal" min="0" step="any" placeholder="Amount paid"></div>
<div><label for="k-payout">Max payout ($, optional)</label><input id="k-payout" type="number" inputmode="decimal" min="0.01" step="any" placeholder="Total payout"></div>
</div>
<div class="form-grid">
<div><label for="k-side">Contract side</label><select id="k-side"><option value="yes">Yes</option><option value="no">No</option></select></div>
<div><label for="k-prob">Win chance (%, optional)</label><input id="k-prob" type="number" inputmode="decimal" min="0" max="100" step="any" placeholder="Use market price"></div>
</div>
<button type="submit" id="k-submit">CHECK LIVE QUOTE</button>
</form>
<div id="k-message" role="status" aria-live="polite"></div>
<div id="k-result" hidden>
<div class="quote-title" id="k-title"></div>
<div class="quote-grid">
<div><span>Live bid per $1 contract</span><strong id="k-bid">—</strong></div>
<div><span>Gross value</span><strong id="k-gross">—</strong></div>
<div><span>Estimated net cash-out</span><strong id="k-net">—</strong></div>
<div><span>Expected value</span><strong id="k-ev">—</strong></div>
</div>
<p class="quote-detail" id="k-detail"></p><p class="quote-detail" id="k-ev-detail"></p>
<p class="quote-detail" id="k-source"></p>
</div>
</section>
</aside>
</div>
<div class="bottom-grid">
<section class="panel"><div class="panel-head"><h2>TOP PROBABILITY BARS</h2><a class="panel-link" href="/daily">View all →</a></div>
<p class="panel-note"><span class="win">Green: QISO pick wins</span> · <span class="loss">Red: pick does not win</span></p>
{''.join(prob_rows) or '<p class="empty">No active market-lined games today.</p>'}</section>
<section class="panel"><div class="panel-head"><h2>{CROSS} INJURY REPORT SNAPSHOT</h2></div>
<p class="panel-note">Today's active games · injury availability</p>
{injury_html}
<a class="full-link" href="/injuries">{CROSS} Open full Injury Report →</a></section>
<section class="panel"><div class="panel-head"><h2>WIN-LOSS BREAKDOWN</h2><a class="panel-link" href="/record">Record →</a></div>
{ring_block}<div class="sport-records">{''.join(breakdown)}</div></section>
</div>
</main>
<footer><div class="ticker"><div class="ticker-label"><span class="live-dot"></span>LIVE Sports Feed</div><div class="ticker-items">{''.join(ticker)}</div></div>
<p class="footer-note">Research &amp; tracking only. Not betting advice. · <a href="/classic">Open classic homepage</a></p></footer>
</div><script>{JS}</script></body></html>'''

    # Reuse the existing browser-saved parlay slip and interface sounds without changing them.
    try:
        from qiso.extras import apply_global_extras
        slate = []
        board_dir = Path(daily or Path(root or ROOT) / 'reports/daily') / 'picks'
        for r in read_csv(board_dir / ('picks-' + d['board_day'] + '.csv')):
            ml = r.get('market_ml_home') if r.get('pick') == r.get('home') else r.get('market_ml_away') if r.get('pick') == r.get('away') else None
            slate.append({'away': txt(r.get('away')), 'home': txt(r.get('home')), 'pick': txt(r.get('pick')),
                          'p': num(r.get('pick_prob')), 'ml': num(ml)})
        doc = apply_global_extras(doc, json.dumps(slate).replace('</', '<' + chr(92) + '/'))
        override = """<style id="cc-extras-overrides">
html body#command-center{background:radial-gradient(ellipse at 50% -10%,rgba(212,175,55,.12),transparent 45%),var(--carbon),linear-gradient(180deg,#0c0e13,#07080b)!important;color:var(--text)!important}
html body#command-center main,html body#command-center p,html body#command-center li{color:inherit}
html body#command-center .muted,html body#command-center .kpi-sub,html body#command-center .panel-note{color:var(--muted)!important}
html body#command-center .topbar{background:#0c0e13!important}
html body#command-center h1.wordmark{color:#eaf6ff;text-shadow:0 0 4px rgba(125,211,252,.95),0 0 10px rgba(56,189,248,.9),0 0 22px rgba(37,99,235,.95),0 0 38px rgba(37,99,235,.7)}
html body#command-center h2{color:#f0dca8}html body#command-center h3{color:#f5f3ed}
html body#command-center .nav-link{color:#e8e3d6!important}
html body#command-center .nav-link.active{color:#ffe9ad!important}
html body#command-center .nav-link.pros-glow{color:#8bffc6!important}
html body#command-center .nav-link.inj-tab{color:#fecdd3!important}
html body#command-center input,html body#command-center select{background:#07080b;color:#f5f3ed}
button.nav-slip-btn{width:auto;min-height:0;margin:0;padding:0;border:0;background:none;box-shadow:none;clip-path:none;color:var(--muted);font:12px/1.5 Inter,system-ui,sans-serif;letter-spacing:0;text-transform:none}
button.nav-slip-btn:hover{color:var(--gold-light);box-shadow:none;filter:none}
#slip-drawer{visibility:hidden}#slip-drawer.open{visibility:visible}
#slip-drawer .slip-leg .rm{width:auto;min-height:28px;margin:0}
.slip-actions button{margin:0}
@media(min-width:1151px){.ticker{gap:10px;padding:12px 14px}.ticker-label{padding-right:10px}.ticker-items{gap:8px 10px}.ticker-items a{gap:5px;font-size:10px}}
</style>
<script>
document.addEventListener('DOMContentLoaded',function(){
 var b=document.getElementById('slip-nav-btn'),m=document.querySelector('.more');
 if(b&&m)m.appendChild(b);
});
</script>"""
        doc = doc.replace('</body>', override + '</body>', 1)
    except Exception:
        logging.getLogger(__name__).exception('Command Center shared extras unavailable')
    # Keep the CLV summary available on the redesigned command-center homepage too.
    try:
        from qiso.clv_badges import inject_home_clv
        doc = inject_home_clv(doc)
    except Exception:
        logging.getLogger(__name__).exception('Homepage CLV section unavailable')
    return doc

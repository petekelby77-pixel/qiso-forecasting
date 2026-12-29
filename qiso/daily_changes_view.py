"""Compact mobile UI for the changelog, edge alerts, and logging picks."""
from __future__ import annotations

import html
import json
import re
from datetime import datetime
from pathlib import Path

from qiso import daily_changes as dc
from qiso import phase1_rules as p1

ROOT = Path(__file__).resolve().parents[1]


def e(v):
    return html.escape('' if v is None else str(v), quote=True)


def _day(doc, page, root):
    picks = Path(root) / 'reports/daily/picks'
    if page == 'daily':
        m = re.search(r'Slate date:\s*(\d{4}-\d{2}-\d{2})', doc) or re.search(r'data-slate="(\d{4}-\d{2}-\d{2})"', doc)
        if m:
            return m.group(1)
    days = dc.picks_days(root, picks)
    today = datetime.now(dc.PT).date().isoformat()
    eligible = [d for d in days if d <= today]
    return (eligible or days or [''])[-1]


def changelog_html(day, root=ROOT):
    root = Path(root)
    c = dc.read_json(dc.changelog_path(day, root)) if day else {}
    alerts = dc.active_alerts(day, root) if day else []
    out = ['<section id="qiso-changelog" aria-label="What changed since yesterday">',
           '<div class="qn-title"><strong>What changed since yesterday</strong>']
    if not isinstance(c, dict) or not c:
        out.append('</div><p class="qn-muted">No changelog has been generated for this slate yet.</p>')
    else:
        prev = c.get('previous_day')
        out.append(f'<span class="qn-muted">{e(c.get("day"))}' + (f' vs {e(prev)}' if prev else '') + '</span></div>')
        rec = c.get('record') or {}
        a, b = rec.get('previous'), rec.get('current')
        if a and b:
            out.append('<div class="qn-record">Official record: '
                       f'{int(a["w"]):,}–{int(a["l"]):,} → <strong>{int(b["w"]):,}–{int(b["l"]):,}</strong>'
                       f' · <span class="qn-win">W {int(rec.get("wins", 0)):+d}</span>'
                       f' <span class="qn-loss">L {int(rec.get("losses", 0)):+d}</span>')
            if a.get('pct') is not None and b.get('pct') is not None:
                out.append(f' · {a["pct"]:.1f}% → {b["pct"]:.1f}%')
            out.append('</div>')
        elif b:
            out.append(f'<div class="qn-record">Official record: {int(b["w"]):,}–{int(b["l"]):,} '
                       '<span class="qn-muted">· previous record unavailable</span></div>')
        counts = c.get('counts') or {}
        total = sum(int(v or 0) for v in counts.values())
        short = {'added': 'added', 'dropped': 'dropped', 'flipped': 'flipped', 'gate_gained': 'new edge passes',
                 'gate_lost': 'lost edge passes', 'line_moves': 'line moves', 'flagged': 'new flags'}
        summary = ' · '.join(f'{int(counts.get(k, 0))} {label}' for k, label in short.items())
        if prev is None:
            out.append('<p class="qn-muted">No previous refresh is available for comparison.</p>')
        elif total == 0:
            out.append('<p class="qn-muted">No changes.</p>')
        else:
            out.append(f'<details class="qn-details"><summary>{e(summary)}</summary><div class="qn-scroll">')
            for k, label in dc.CATEGORIES.items():
                items = (c.get('changes') or {}).get(k) or []
                if not items:
                    continue
                out.append(f'<h4>{e(label)} ({len(items)})</h4><ul>')
                for it in items:
                    out.append(f'<li><span class="qn-muted">{e(it.get("sport"))}</span> '
                               f'<strong>{e(it.get("game"))}</strong><br>{e(it.get("text"))}</li>')
                out.append('</ul></li>'.replace('</ul></li>', '</ul>'))
            out.append('<p class="qn-muted">Edge filter: at least +3 points after injuries, with no market-disagreement flag and not benched.</p>'
                       '</div></details>')
    if alerts:
        items = ''.join(f'<li>{e(dc.alert_text(a))}</li>' for a in alerts)
        out.append(f'<details class="qn-details" id="qiso-edge-alerts" open><summary>Edge moved more than 2 pts ({len(alerts)})</summary>'
                   f'<ul class="qn-scroll">{items}</ul></details>')
    else:
        out.append('<div class="qn-muted qn-noalerts" id="qiso-edge-alerts">Edge alerts: none</div>')
    out.append('</section>')
    return ''.join(out)


def _form_data(r, v2):
    home, away = p1._s(r.get('home')), p1._s(r.get('away'))
    pick = p1._s(r.get('pick'))
    headline = p1._s(v2.get('v2_pick')) or pick
    hp = p1._f(v2.get('v2_pick_prob'))
    if not p1._s(v2.get('v2_pick')) or hp is None:
        hp = p1._f(r.get('pick_prob'))
    spread = p1._f(r.get('market_home_spread'))
    total = p1._f(r.get('market_total'))

    def odds(side):
        x = p1._f(r.get(f'market_ml_{side}'))
        return int(x) if x is not None and abs(x) >= 100 else None

    options = []
    def opt(market, side, line=None, price=None):
        options.append({'market': market, 'side': side, 'line': line, 'odds': price})

    opt('moneyline', away, None, odds('away'))
    opt('moneyline', home, None, odds('home'))
    opt('spread', away, -spread if spread is not None and spread != 0 else spread)
    opt('spread', home, spread)
    opt('total', 'Over', total)
    opt('total', 'Under', total)
    default = next((i for i, o in enumerate(options) if o['market'] == 'moneyline' and o['side'] == headline), 0)

    ats = p1._s(r.get('ats_lean')).strip()
    ats_side = home if home and ats.startswith(home + ' ') else away if away and ats.startswith(away + ' ') else ''
    ou = dc.total_side(r.get('over_under_pick'))
    ou_text = f'{ou} {total:g}' if ou and total is not None else ''
    return {
        'matchup': f'{away} @ {home}',
        'event_id': p1._row_key(r)[1],
        'sport': p1._league_key(r.get('sport')),
        'game_date': p1._s(r.get('start_pt'))[:10],
        'model_pick': headline,
        'model_prob': hp,
        'model_ats_side': ats_side,
        'model_ats': ats if ats_side else '',
        'model_total_side': ou,
        'model_total': ou_text,
        'options': options,
        'default': default,
    }


def _div_end(doc, start):
    depth = 0
    for m in re.finditer(r'<(/?)div\b[^>]*>', doc[start:], re.I):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return start + m.start(), start + m.end()
    return None, None


CSS = """<style id="qiso-daily-changes-css">
#qiso-changelog{box-sizing:border-box;max-width:1160px;margin:12px auto;padding:10px 12px;border:1px solid rgba(212,175,55,.38);border-radius:10px;
background:repeating-linear-gradient(45deg,rgba(255,255,255,.025) 0 2px,transparent 2px 4px),#101214;color:#e5e7eb;font-size:.84rem;line-height:1.4;overflow-wrap:anywhere;text-align:left}
#qiso-changelog *{box-sizing:border-box}
#qiso-changelog .qn-title{display:flex;justify-content:space-between;align-items:baseline;gap:4px 10px;flex-wrap:wrap;font-size:.95rem;color:#f0d78c}
#qiso-changelog .qn-muted{color:#a1a8b3;font-size:.78rem;font-weight:400}
#qiso-changelog .qn-record{margin:5px 0}
#qiso-changelog .qn-win{color:#4ade80}#qiso-changelog .qn-loss{color:#f87171}
#qiso-changelog summary{cursor:pointer;min-height:44px;padding:11px 0;box-sizing:border-box;font-size:.8rem}
#qiso-changelog .qn-scroll{max-height:360px;overflow-y:auto;-webkit-overflow-scrolling:touch}
#qiso-changelog h4{margin:8px 0 3px;color:#f0d78c;font-size:.8rem}
#qiso-changelog ul{margin:0;padding-left:18px}#qiso-changelog li{margin:4px 0}
#qiso-changelog .qn-details+#qiso-edge-alerts{border-top:1px solid rgba(255,255,255,.1)}
#qiso-changelog p{margin:4px 0}
.qn-actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:6px}
.qn-badge{display:inline-block;padding:3px 8px;border-radius:999px;font-size:.76rem;font-weight:700;white-space:nowrap;border:1px solid}
.qn-badge.up{color:#86efac;border-color:rgba(74,222,128,.55);background:rgba(34,197,94,.13)}
.qn-badge.down{color:#fca5a5;border-color:rgba(248,113,113,.55);background:rgba(239,68,68,.13)}
.qn-log{appearance:none;-webkit-appearance:none;min-height:44px;min-width:100px;padding:8px 14px;border:1px solid #c9a95b;border-radius:8px;
background:#1b1912;color:#f5dfaa;font:600 14px/1.2 system-ui,-apple-system,sans-serif;cursor:pointer;touch-action:manipulation;white-space:nowrap}
#qn-dialog{box-sizing:border-box;width:min(440px,calc(100vw - 20px));max-width:none;max-height:calc(100dvh - 20px);overflow:auto;padding:16px;
border:1px solid #c9a95b;border-radius:14px;background:#101214;color:#f1f5f9;font:16px/1.4 system-ui,-apple-system,sans-serif;text-align:left;margin:auto}
#qn-dialog::backdrop{background:rgba(0,0,0,.75)}
#qn-dialog *{box-sizing:border-box}
#qn-dialog h3{margin:0 0 4px;color:#f0d78c;font-size:1.2rem}
#qn-dialog .qn-note{margin:0 0 12px;color:#a1a8b3;font-size:.82rem}
#qn-dialog label{display:block;margin:0 0 10px;font-size:.82rem;color:#cbd5e1}
#qn-dialog input,#qn-dialog select,#qn-dialog textarea{display:block;width:100%;min-height:46px;margin-top:4px;padding:9px 10px;border:1px solid #3f4650;
border-radius:8px;background:#08090b;color:#fff;font:16px system-ui,-apple-system,sans-serif}
#qn-dialog input[readonly]{color:#cbd5e1}
#qn-dialog .qn-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 10px}
#qn-dialog .qn-buttons{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:14px}
#qn-dialog button{min-height:48px;padding:10px;border-radius:8px;border:1px solid #59616b;background:#202329;color:#fff;font:600 16px system-ui,sans-serif;cursor:pointer;touch-action:manipulation}
#qn-dialog button[type=submit]{background:#166534;border-color:#4ade80}
#qn-dialog button:disabled{opacity:.6}
#qn-dialog [hidden]{display:none!important}
#qn-msg{margin:8px 0 0;font-size:.9rem}
#qn-msg.error{color:#fca5a5}#qn-msg.ok{color:#86efac}
#qn-dialog a{color:#7dd3fc}
@media(max-width:600px){#qiso-changelog{margin:10px 8px;width:auto} }
</style>"""

DIALOG = """<dialog id="qn-dialog" aria-labelledby="qn-dialog-title"><form id="qn-form">
<h3 id="qn-dialog-title">Log my bet</h3>
<p class="qn-note">Saves to Human Intuition for tracking only. This does not place a bet.</p>
<label>Game<input name="matchup" readonly></label>
<label>Side<select name="choice" required></select></label>
<div class="qn-grid">
<label id="qn-line-wrap">Line<input name="line" type="number" step="any" inputmode="text" autocomplete="off"></label>
<label>Odds (American)<input name="odds" type="text" inputmode="text" autocomplete="off" placeholder="Unknown"></label>
<label>Stake ($)<input name="stake" type="number" min="0.01" step="0.01" inputmode="decimal" required placeholder="0.00"></label>
</div>
<label>Note (optional)<textarea name="note" rows="2" maxlength="400"></textarea></label>
<p id="qn-msg" role="status" aria-live="polite"></p>
<div class="qn-buttons"><button type="button" id="qn-cancel">Cancel</button><button type="submit" id="qn-save">Save bet</button></div>
</form></dialog>"""

JS = r"""<script id="qiso-card-log-js">
(function(){
 var dataEl=document.getElementById('qn-data'), dialog=document.getElementById('qn-dialog');
 if(!dataEl||!dialog)return;
 var data=JSON.parse(dataEl.textContent), form=document.getElementById('qn-form');
 var msg=document.getElementById('qn-msg'), save=document.getElementById('qn-save'), cancel=document.getElementById('qn-cancel');
 var current=null, requestId='', busy=false, opener=null;
 function signed(n){return n==null?'':(n>0?'+':n<0?'':'+')+n;}
 function label(o){
   if(o.market==='moneyline')return o.side+' — Moneyline';
   if(o.market==='spread')return o.side+' — Spread '+(o.line==null?'(no line)':signed(o.line));
   return o.side+' — Total '+(o.line==null?'(no line)':o.line);
 }
 function selected(){return current.options[Number(form.elements.choice.value)];}
 function fill(){
   var o=selected(), lined=o.market!=='moneyline';
   document.getElementById('qn-line-wrap').hidden=!lined;
   form.elements.line.disabled=!lined;form.elements.line.required=lined;
   form.elements.line.value=o.line==null?'':o.line;
   form.elements.odds.value=o.odds==null?'':signed(o.odds);
 }
 function close(){if(busy)return;if(dialog.open)dialog.close();else dialog.removeAttribute('open');if(opener)opener.focus();}
 document.addEventListener('click',function(ev){
   var b=ev.target.closest?ev.target.closest('.qn-log'):null;
   if(!b)return;
   ev.preventDefault();ev.stopPropagation();
   current=data[b.getAttribute('data-qn')];if(!current)return;
   opener=b;form.reset();msg.textContent='';msg.className='';save.disabled=false;
   requestId=(window.crypto&&crypto.randomUUID)?crypto.randomUUID():String(Date.now())+'-'+Math.random().toString(16).slice(2);
   form.elements.matchup.value=current.matchup;
   var sel=form.elements.choice;sel.textContent='';
   current.options.forEach(function(o,i){var el=document.createElement('option');el.value=String(i);el.textContent=label(o);sel.appendChild(el);});
   sel.value=String(current.default);fill();
   if(typeof dialog.showModal==='function')dialog.showModal();else dialog.setAttribute('open','');
 });
 form.elements.choice.addEventListener('change',fill);
 form.elements.line.addEventListener('input',function(){
   if(!current)return;
   var o=selected();
   // A changed line no longer necessarily has the original price.
   form.elements.odds.value=(o.line!=null&&Number(form.elements.line.value)===o.line&&o.odds!=null)?signed(o.odds):'';
 });
 cancel.addEventListener('click',close);
 dialog.addEventListener('cancel',function(ev){if(busy)ev.preventDefault();});
 form.addEventListener('submit',function(ev){
   ev.preventDefault();if(busy||!current)return;
   var o=selected(), f=form.elements;
   var body={matchup:current.matchup,event_id:current.event_id,sport:current.sport,game_date:current.game_date,
     market:o.market,side:o.side,line:o.market==='moneyline'?'':f.line.value,odds:f.odds.value,
     stake:f.stake.value,note:f.note.value,model_pick:current.model_pick,model_prob:current.model_prob,
     model_market:'moneyline',model_side:current.model_pick,request_id:requestId};
   if(o.market==='spread'){body.model_market=current.model_ats_side?'spread':'';body.model_side=current.model_ats_side;body.model_market_pick=current.model_ats;}
   if(o.market==='total'){body.model_market=current.model_total_side?'total':'';body.model_side=current.model_total_side;body.model_market_pick=current.model_total;}
   busy=true;save.disabled=true;cancel.disabled=true;msg.className='';msg.textContent='Saving…';
   fetch('/api/intuition/card',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
   .then(function(r){return r.json().then(function(d){if(!r.ok||!d.ok)throw new Error(d.error||'Could not save');return d;});})
   .then(function(){
     msg.className='ok';msg.textContent='Saved to Human Intuition. ';
     var a=document.createElement('a');a.href='/intuition#hi-log-card';a.textContent='View log';msg.appendChild(a);
     cancel.textContent='Done';save.disabled=true;
   })
   .catch(function(err){msg.className='error';msg.textContent=(err&&err.message)||'Could not save';save.disabled=false;})
   .finally(function(){busy=false;cancel.disabled=false;});
 });
 dialog.addEventListener('close',function(){cancel.textContent='Cancel';});
})();
</script>"""


def inject(doc, page, root=ROOT):
    root = Path(root)
    if 'id="qiso-changelog"' in doc:
        return doc
    day = _day(doc, page, root)
    picks = root / 'reports/daily/picks'
    _, rows = p1._read_csv(picks / f'picks-{day}.csv') if day else ([], [])
    v2 = p1.load_v2_map(day, picks) if day else {}
    alerts = {a['key']: a for a in dc.active_alerts(day, root)} if day else {}
    by_game = {}
    for r in rows:
        mu = f"{p1._s(r.get('away'))} @ {p1._s(r.get('home'))}"
        by_game[(p1._league_key(r.get('sport')), re.sub(r'\s+', ' ', mu).strip())] = r
    data = {}

    def find(league, mu):
        mu = re.sub(r'\s+', ' ', mu).strip()
        return by_game.get((p1._league_key(league), mu))

    def actions(r):
        k = dc.key(r)
        if k not in data:
            data[k] = _form_data(r, v2.get(p1._row_key(r), {}))
        a = alerts.get(k)
        badge = ''
        if a:
            direction = 'up' if a['delta'] > 0 else 'down'
            badge = f'<span class="qn-badge {direction}" title="{e(dc.alert_text(a))}">{e(a["label"])}</span>'
        game = data[k]['matchup']
        return (f'<div class="qn-actions">{badge}<button type="button" class="qn-log" data-qn="{e(k)}" '
                f'aria-label="Log my bet: {e(game)}">Log my bet</button></div>')

    missing = 0
    if page == 'daily':
        def row_sub(m):
            nonlocal missing
            row = m.group(0)
            tag = row[:row.find('>') + 1]
            lg = re.search(r'data-league="([^"]*)"', tag)
            cells = list(re.finditer(r'<td([^>]*)>(.*?)</td>', row, re.S))
            if not lg or len(cells) < 3:
                return row
            mu = p1._text(re.split(r'<span class="badge unlined"', cells[1].group(2))[0])
            r = find(html.unescape(lg.group(1)), mu)
            if r is None:
                missing += 1
                return row
            end = cells[2].end(2)
            return row[:end] + actions(r) + row[end:]

        doc = re.sub(r'<tr\b[^>]*\bdata-league="[^"]*"[^>]*>.*?</tr>', row_sub, doc, flags=re.S)
        out, pos = [], 0
        for m in re.finditer(r'<div class="top-card"[^>]*>', doc):
            start = m.start()
            if start < pos:
                continue
            inner_end, end = _div_end(doc, start)
            if inner_end is None:
                continue
            card = doc[start:end]
            lg = re.search(r'<div class="row-between"><strong>(.*?)</strong>', card, re.S)
            mm = re.search(r'<div class="matchup">(.*?)</div>', card, re.S)
            if lg and mm:
                r = find(p1._text(lg.group(1)), p1._text(mm.group(1)))
                if r is not None:
                    out.append(doc[pos:inner_end] + actions(r))
                    pos = inner_end
        out.append(doc[pos:])
        doc = ''.join(out)
    else:
        def home_sub(m):
            card = m.group(0)
            lg = re.search(r'<span class="sport">(.*?)</span>', card, re.S)
            mm = re.search(r'<h3>(.*?)</h3>', card, re.S)
            if not lg or not mm:
                return card
            r = find(p1._text(lg.group(1)), p1._text(mm.group(1)))
            if r is None:
                return card
            end = card.rfind('</article>')
            return card[:end] + actions(r) + card[end:]
        doc = re.sub(r'<article class="game"(?:\s[^>]*)?>.*?</article>', home_sub, doc, flags=re.S)

    box = changelog_html(day, root)
    placed = False
    if page == 'daily':
        m = re.search(r'<p\b[^>]*>\s*Slate date:.*?</p>', doc, re.S)
        if m:
            doc = doc[:m.end()] + box + doc[m.end():]
            placed = True
    if not placed:
        m = re.search(r'<main\b[^>]*>', doc)
        if m:
            doc = doc[:m.end()] + box + doc[m.end():]
        else:
            m = re.search(r'<body\b[^>]*>', doc)
            doc = doc[:m.end()] + box + doc[m.end():] if m else box + doc

    payload = json.dumps(data, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
    extra = DIALOG + '<script type="application/json" id="qn-data">' + payload + '</script>' + JS
    if '</body>' in doc:
        i = doc.rfind('</body>')
        doc = doc[:i] + extra + doc[i:]
    else:
        doc += extra
    if '</head>' in doc:
        doc = doc.replace('</head>', CSS + '</head>', 1)
    else:
        doc = CSS + doc
    return doc

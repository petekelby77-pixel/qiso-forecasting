"""Stock Intelligence landing page for Rock City Read / QISO.

The first release is intentionally data-honest: it presents the stock workflow
without fabricating quotes or probabilities. Market data and QISO forecasts
remain explicitly unavailable until their source adapters are connected.
"""
from html import escape


def stock_page():
    watchlist = ("SPY", "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "TSLA")
    symbols = "".join(
        f'<button class="ticker" type="button" data-symbol="{escape(s)}">{escape(s)}</button>'
        for s in watchlist
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#090d16">
<title>Stock Intelligence | Rock City Read · QISO</title>
<style>
:root{{--bg:#090d16;--panel:#111a29;--panel2:#0c1421;--line:#26384d;--gold:#dfc17d;--blue:#55b9e9;--text:#f4f6fa;--muted:#a8b5c6;--green:#55c99a;--red:#e77979}}
*{{box-sizing:border-box}}body{{margin:0;background:radial-gradient(ellipse at 12% 0%,#17283b 0,#090d16 48%);color:var(--text);font:15px/1.5 Inter,system-ui,-apple-system,sans-serif}}
a{{color:var(--blue);text-decoration:none}}.top{{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap;padding:16px 24px;background:#070b12;border-bottom:1px solid var(--line)}}
.brand{{font-weight:800;letter-spacing:.04em;color:var(--gold)}}.brand small{{display:block;color:var(--muted);font-size:10px;letter-spacing:.2em}}
.nav{{display:flex;gap:8px;flex-wrap:wrap}}.nav a{{padding:8px 12px;border-radius:8px;color:var(--muted);font-weight:650}}.nav a.active,.nav a:hover{{background:#172437;color:var(--gold)}}
main{{max-width:1240px;margin:28px auto;padding:0 20px 60px}}.eyebrow{{color:var(--blue);font-size:11px;font-weight:800;letter-spacing:.19em;text-transform:uppercase}}
h1{{font-size:clamp(27px,4vw,42px);line-height:1.08;margin:8px 0;color:var(--gold)}}h2{{font-size:17px;margin:0 0 14px}}.sub{{color:var(--muted);max-width:760px;margin:0}}
.toolbar{{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:22px 0}}.status{{border:1px solid #6b5830;color:var(--gold);background:#292315;border-radius:999px;padding:6px 11px;font-size:11px;font-weight:800;letter-spacing:.08em}}
.search{{display:flex;gap:8px;margin-left:auto}}input{{background:#0b1320;border:1px solid var(--line);color:var(--text);padding:10px 12px;border-radius:9px;min-width:130px}}button{{cursor:pointer}}
.grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}}.panel{{background:linear-gradient(145deg,#142235,#0e1725);border:1px solid var(--line);border-radius:15px;padding:19px;box-shadow:0 10px 30px #0003}}
.panel-head{{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:15px}}.tag{{font-size:10px;color:var(--muted);border:1px solid var(--line);border-radius:999px;padding:4px 8px;text-transform:uppercase;letter-spacing:.08em}}
.metrics{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}}.metric{{background:#0b1421;border:1px solid #22334a;border-radius:10px;padding:13px;min-height:86px}}.metric label{{display:block;color:var(--muted);font-size:10px;text-transform:uppercase;letter-spacing:.1em}}.metric strong{{display:block;font-size:23px;margin-top:7px;color:#fff}}.metric small{{color:var(--muted);font-size:10px}}
.blank{{color:#718196}}.forecast{{border-color:#5a4a2b;background:linear-gradient(145deg,#1c2632,#151c28)}}.forecast .metric strong{{color:var(--gold)}}.wide{{grid-column:1/-1}}
.tickers{{display:flex;gap:8px;flex-wrap:wrap}}.ticker{{background:#0b1421;border:1px solid #31465e;color:#d9e5f2;border-radius:8px;padding:8px 12px;font-weight:750}}.ticker:hover,.ticker.selected{{border-color:var(--gold);color:var(--gold)}}
.split{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}.rows{{display:grid;gap:10px}}.row{{display:flex;justify-content:space-between;gap:12px;border-bottom:1px solid #22334a;padding:8px 0;color:var(--muted)}}.row b{{color:var(--text);font-weight:650}}
.note{{border-left:3px solid var(--blue);padding:10px 13px;background:#0c1928;color:var(--muted);border-radius:0 8px 8px 0;font-size:12px;margin-top:14px}}
.footer{{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;color:#718196;font-size:11px;margin-top:20px}}
@media(max-width:760px){{.grid,.split{{grid-template-columns:1fr}}.wide{{grid-column:auto}}.metrics{{grid-template-columns:repeat(2,minmax(0,1fr))}}.search{{margin-left:0;width:100%}}.search input{{flex:1}}}}
</style>
</head>
<body>
<header class="top">
  <div class="brand">R · ROCK CITY READ <small>POWERED BY QISO</small></div>
  <nav class="nav" aria-label="Main navigation">
    <a href="/">Home</a><a href="/daily">Sports</a><a href="/crypto">Crypto</a><a class="active" href="/stocks">Stocks</a>
  </nav>
</header>
<main>
  <div class="eyebrow">QISO · Market Intelligence Department</div>
  <h1>Stock Intelligence</h1>
  <p class="sub">A research-first view of the U.S. equity market. Separate verified market facts from QISO's independently timestamped forecasts. No trading or order execution.</p>
  <div class="toolbar">
    <span class="status">PAPER RESEARCH · DATA FEED NOT CONNECTED</span>
    <form class="search" id="symbol-form"><input id="symbol" aria-label="Stock ticker" maxlength="10" value="SPY" placeholder="Ticker, e.g. NVDA"><button class="ticker" type="submit">View symbol</button></form>
  </div>
  <div class="grid">
    <section class="panel">
      <div class="panel-head"><h2>Verified Market Data</h2><span class="tag">Observed facts only</span></div>
      <div class="metrics">
        <div class="metric"><label>Symbol</label><strong id="symbol-label">SPY</strong><small>Selected instrument</small></div>
        <div class="metric"><label>Last price</label><strong class="blank">—</strong><small>Awaiting quote source</small></div>
        <div class="metric"><label>Daily change</label><strong class="blank">—</strong><small>Price and percent</small></div>
        <div class="metric"><label>Volume</label><strong class="blank">—</strong><small>Shares traded</small></div>
        <div class="metric"><label>Previous close</label><strong class="blank">—</strong><small>Last regular session</small></div>
        <div class="metric"><label>Sector / category</label><strong class="blank">—</strong><small>Instrument metadata</small></div>
      </div>
      <div class="note">No quote is displayed until a source, timestamp, and freshness check are available. A blank is more honest than a stale or invented number.</div>
    </section>
    <section class="panel forecast">
      <div class="panel-head"><h2>QISO Forecast</h2><span class="tag">Independent model</span></div>
      <div class="metrics">
        <div class="metric"><label>Direction</label><strong class="blank">—</strong><small>Up / down / neutral</small></div>
        <div class="metric"><label>Probability</label><strong class="blank">—</strong><small>Calibrated likelihood</small></div>
        <div class="metric"><label>Horizon</label><strong class="blank">—</strong><small>1 / 5 / 20 / 60 sessions</small></div>
        <div class="metric"><label>Model version</label><strong class="blank">—</strong><small>Versioned forecast</small></div>
        <div class="metric"><label>Forecast time</label><strong class="blank">—</strong><small>Immutable timestamp</small></div>
        <div class="metric"><label>Confidence status</label><strong class="blank">—</strong><small>Validated / provisional</small></div>
      </div>
      <div class="note">Forecasts stay unpublished until source coverage, model validation, and leakage checks pass. No probability is being claimed in this first release.</div>
    </section>
    <section class="panel wide">
      <div class="panel-head"><h2>Starter Coverage · S&P 500</h2><span class="tag">Universe shortlist</span></div>
      <div class="tickers" id="tickers">{symbols}</div>
      <p class="sub" style="margin-top:12px;font-size:12px">Initial symbols are a navigation shortlist, not recommendations or live rankings. Broader S&P 500 constituent coverage comes after the data adapter is verified.</p>
    </section>
    <section class="panel">
      <div class="panel-head"><h2>What Is Moving the Market?</h2><span class="tag">Evidence queue</span></div>
      <div class="rows">
        <div class="row"><b>Rates and Federal Reserve</b><span>Not connected</span></div>
        <div class="row"><b>Inflation and employment</b><span>Not connected</span></div>
        <div class="row"><b>Earnings and guidance</b><span>Not connected</span></div>
        <div class="row"><b>Sector breadth and rotation</b><span>Not connected</span></div>
        <div class="row"><b>News and corporate events</b><span>Not connected</span></div>
      </div>
    </section>
    <section class="panel">
      <div class="panel-head"><h2>Human vs Market vs QISO</h2><span class="tag">Disagreement log</span></div>
      <div class="rows">
        <div class="row"><b>Market consensus</b><span>Awaiting source</span></div>
        <div class="row"><b>Human thesis</b><span>Not recorded</span></div>
        <div class="row"><b>QISO thesis</b><span>Not generated</span></div>
        <div class="row"><b>Exceptions / disagreement</b><span>None recorded</span></div>
      </div>
      <div class="note">Every disagreement will retain its original timestamp and be graded against the eventual outcome.</div>
    </section>
    <section class="panel wide">
      <div class="panel-head"><h2>Integrity & Forecast Audit</h2><span class="tag">Required before scoring</span></div>
      <div class="split">
        <div class="rows">
          <div class="row"><b>Source and as-of timestamp</b><span>Required</span></div>
          <div class="row"><b>Freshness / missingness checks</b><span>Required</span></div>
          <div class="row"><b>Split and dividend adjustments</b><span>Required</span></div>
        </div>
        <div class="rows">
          <div class="row"><b>Brier score and log loss</b><span>Pending data</span></div>
          <div class="row"><b>Calibration and baselines</b><span>Pending data</span></div>
          <div class="row"><b>Chronological holdout</b><span>Not yet run</span></div>
        </div>
      </div>
    </section>
  </div>
  <div class="footer"><span>ROCK CITY READ · POWERED BY QISO</span><span>Research only · No brokerage connection · No trades placed</span></div>
</main>
<script>
const label=document.getElementById('symbol-label'), input=document.getElementById('symbol');
function chooseSymbol(value){{const s=String(value||'SPY').trim().toUpperCase().replace(/[^A-Z0-9.\\-]/g,'').slice(0,10)||'SPY';input.value=s;label.textContent=s;document.querySelectorAll('.ticker[data-symbol]').forEach(b=>b.classList.toggle('selected',b.dataset.symbol===s));}}
document.getElementById('symbol-form').addEventListener('submit',e=>{{e.preventDefault();chooseSymbol(input.value);}});
document.getElementById('tickers').addEventListener('click',e=>{{const b=e.target.closest('[data-symbol]');if(b)chooseSymbol(b.dataset.symbol);}});
chooseSymbol('SPY');
</script>
</body></html>"""

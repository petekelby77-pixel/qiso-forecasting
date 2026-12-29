"""Display-only crypto forecast tracker for QISO.

Forecasts BTC, ETH, XRP (and optionally SOL) over 1d / 7d / 30d horizons with a
transparent baseline model, logs every forecast to data/crypto/forecasts.csv,
and grades forecasts whose target daily close has passed.

No trading, no orders, no money. Nothing here touches the website.

Timing convention
-----------------
* Daily candles are UTC days (Binance.US klines). The "close" of UTC date D is
  the price at D+1 00:00 UTC (D 16:00 PST / 17:00 PDT).
* A forecast made at time t uses the live spot price as the reference.
* Horizon h targets the close of UTC date (UTC date of t) + (h - 1). So a 1d
  forecast targets the next UTC daily close (at most 24h ahead), 7d targets
  6 days after that, 30d 29 days after that.
* Only completed daily candles are used as model inputs.

Model (crypto-baseline-v1)
-------------------------
On daily log returns r_i = ln(C_i / C_{i-1}) of completed closes:
* sigma_d  = sample stdev of the last 30 daily log returns.
* mom_d    = mean of the last 7 daily log returns, shrunk by MOM_SHRINK.
* mr_d     = mean-reversion drift: -(ln(spot / SMA_30)) / 30, shrunk by MR_SHRINK.
* drift_d  = 0.5 * mom_d + 0.5 * mr_d.
* Horizon length in days: tau = h - 1 + fraction of the current UTC day left.
* mu = drift_d * tau ;  sd = sigma_d * sqrt(tau).
* predicted close = spot * exp(mu).
* prob_up = Phi(mu / sd)  (log-normal assumption), direction = up if prob_up >= 0.5.
* 1-sd range = predicted close * exp(-sd) .. predicted close * exp(+sd).
Naive baseline logged alongside: "no change" price = spot, prob_up = 0.5.
"""
from __future__ import annotations

import csv
import json
import math
import os
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

PT = ZoneInfo("America/Los_Angeles")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data", "crypto")
FORECASTS_CSV = os.path.join(DATA_DIR, "forecasts.csv")
RECORD_CSV = os.path.join(DATA_DIR, "record.csv")

MODEL_VERSION = "crypto-baseline-v1 (momentum + mean reversion, display-only)"
DEFAULT_ASSETS = ["BTC", "ETH", "XRP"]
OPTIONAL_ASSETS = ["SOL"]
HORIZONS = {"1d": 1, "7d": 7, "30d": 30}

BINANCE_SYMBOL = {"BTC": "BTCUSD", "ETH": "ETHUSD", "XRP": "XRPUSD", "SOL": "SOLUSD"}
COINGECKO_ID = {"BTC": "bitcoin", "ETH": "ethereum", "XRP": "ripple", "SOL": "solana"}

VOL_WINDOW = 30
MOM_WINDOW = 7
MA_WINDOW = 30
MOM_SHRINK = 0.5
MR_SHRINK = 0.5
BLEND_MOM = 0.5

FORECAST_FIELDS = [
    "run_id", "run_time_pt", "run_time_utc", "asset", "horizon", "horizon_days",
    "target_date_utc", "target_close_utc", "spot", "spot_source", "history_source",
    "last_completed_close_date_utc", "direction", "prob_up", "prob_direction",
    "predicted_close", "range_low_1sd", "range_high_1sd", "sigma_horizon",
    "expected_log_return", "tau_days", "daily_vol", "momentum_daily", "meanrev_daily",
    "baseline_direction", "baseline_prob_up", "baseline_predicted_close",
    "kalshi_ticker", "kalshi_prob_up", "kalshi_note", "model_version", "display_only",
    "actual_close", "actual_direction", "result", "abs_error", "baseline_abs_error",
    "pct_error", "brier", "baseline_brier", "graded_at_pt",
]

RECORD_FIELDS = [
    "asset", "horizon", "forecasts_logged", "graded", "pending", "wins", "losses",
    "pushes", "hit_rate", "mean_brier", "mean_baseline_brier", "brier_skill_vs_baseline",
    "mae", "baseline_mae", "kalshi_graded", "mean_kalshi_brier", "first_run_pt",
    "last_run_pt", "updated_at_pt",
]


# ---------------------------------------------------------------- utilities
def _get_json(url, timeout=20, retries=2):
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={
                "Accept": "application/json", "User-Agent": "QISO-crypto-tracker/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001 - record and retry
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"GET failed {url}: {last}")


def norm_cdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _mean(xs):
    return sum(xs) / len(xs)


def _stdev(xs):
    m = _mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def fmt_price(x):
    if x is None or x == "":
        return ""
    x = float(x)
    if x >= 1000:
        return f"{x:,.2f}"
    if x >= 1:
        return f"{x:,.4f}"
    return f"{x:.6f}"


# ---------------------------------------------------------------- price data
def fetch_binance_us(asset, limit=400):
    """Return (completed [(date, close)], spot, spot_source)."""
    sym = BINANCE_SYMBOL[asset]
    rows = _get_json(f"https://api.binance.us/api/v3/klines?symbol={sym}&interval=1d&limit={limit}")
    if not isinstance(rows, list) or not rows:
        raise RuntimeError(f"Binance.US returned no klines for {sym}")
    now_ms = int(time.time() * 1000)
    completed = []
    for k in rows:
        d = datetime.fromtimestamp(k[0] / 1000, timezone.utc).date()
        if int(k[6]) < now_ms:
            completed.append((d, float(k[4])))
    tick = _get_json(f"https://api.binance.us/api/v3/ticker/price?symbol={sym}")
    spot = float(tick["price"])
    return completed, spot, "binance.us last trade"


def fetch_coingecko(asset):
    cid = COINGECKO_ID[asset]
    data = _get_json(
        f"https://api.coingecko.com/api/v3/coins/{cid}/market_chart?vs_currency=usd&days=365&interval=daily")
    prices = data.get("prices") or []
    if len(prices) < 60:
        raise RuntimeError(f"CoinGecko returned too few points for {cid}")
    today_utc = datetime.now(timezone.utc).date()
    completed = []
    for ts, p in prices:
        d = datetime.fromtimestamp(ts / 1000, timezone.utc).date()
        # CoinGecko daily points are stamped 00:00 UTC and hold the price at that
        # moment, i.e. the close of the previous UTC day.
        close_day = d - timedelta(days=1)
        if d <= today_utc and datetime.fromtimestamp(ts / 1000, timezone.utc).hour == 0:
            completed.append((close_day, float(p)))
    spot_data = _get_json(f"https://api.coingecko.com/api/v3/simple/price?ids={cid}&vs_currencies=usd")
    spot = float(spot_data[cid]["usd"])
    return completed, spot, "coingecko simple price"


def fetch_prices(asset):
    errors = []
    for name, fn in (("binance.us", fetch_binance_us), ("coingecko", fetch_coingecko)):
        try:
            completed, spot, spot_source = fn(asset)
            if len(completed) < MA_WINDOW + 5:
                raise RuntimeError(f"only {len(completed)} completed daily closes")
            if not spot or spot <= 0:
                raise RuntimeError("bad spot price")
            return {"completed": completed, "spot": spot, "spot_source": spot_source,
                    "history_source": name, "errors": errors}
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}: {exc}")
    raise RuntimeError(f"No price source worked for {asset}: {'; '.join(errors)}")


# ---------------------------------------------------------------- model
def model_forecast(completed, spot, horizon_days, now_utc):
    closes = [c for _, c in completed]
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
    sigma_d = _stdev(rets[-VOL_WINDOW:])
    mom_raw = _mean(rets[-MOM_WINDOW:])
    sma = _mean(closes[-MA_WINDOW:])
    dev = math.log(spot / sma)
    mom_d = MOM_SHRINK * mom_raw
    mr_d = -MR_SHRINK * dev / MA_WINDOW
    drift_d = BLEND_MOM * mom_d + (1 - BLEND_MOM) * mr_d

    day_start = datetime(now_utc.year, now_utc.month, now_utc.day, tzinfo=timezone.utc)
    frac_left = 1.0 - (now_utc - day_start).total_seconds() / 86400.0
    tau = (horizon_days - 1) + frac_left
    mu = drift_d * tau
    sd = sigma_d * math.sqrt(tau)
    predicted = spot * math.exp(mu)
    prob_up = norm_cdf(mu / sd) if sd > 0 else (0.5 if mu == 0 else (1.0 if mu > 0 else 0.0))
    direction = "up" if prob_up >= 0.5 else "down"
    return {
        "direction": direction,
        "prob_up": prob_up,
        "prob_direction": prob_up if direction == "up" else 1 - prob_up,
        "predicted_close": predicted,
        "range_low_1sd": predicted * math.exp(-sd),
        "range_high_1sd": predicted * math.exp(sd),
        "sigma_horizon": sd,
        "expected_log_return": mu,
        "tau_days": tau,
        "daily_vol": sigma_d,
        "momentum_daily": mom_d,
        "meanrev_daily": mr_d,
        "sma_30": sma,
    }


def target_for(now_utc, horizon_days):
    d = now_utc.date() + timedelta(days=horizon_days - 1)
    close_at = datetime(d.year, d.month, d.day, tzinfo=timezone.utc) + timedelta(days=1)
    return d, close_at


# ---------------------------------------------------------------- CSV io
def read_forecasts(path=FORECASTS_CSV):
    if not os.path.exists(path):
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def write_forecasts(rows, path=FORECASTS_CSV):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FORECAST_FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FORECAST_FIELDS})
    os.replace(tmp, path)


def append_forecasts(new_rows, path=FORECASTS_CSV):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    exists = os.path.exists(path) and os.path.getsize(path) > 0
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FORECAST_FIELDS, extrasaction="ignore")
        if not exists:
            w.writeheader()
        for r in new_rows:
            w.writerow({k: r.get(k, "") for k in FORECAST_FIELDS})


# ---------------------------------------------------------------- forecast run
def run_forecast(assets=None, now=None, path=FORECASTS_CSV, allow_duplicate=False):
    assets = assets or list(DEFAULT_ASSETS)
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_pt = now_utc.astimezone(PT)
    run_id = "qiso-crypto-" + now_pt.strftime("%Y%m%d-%H%M") + "PT"
    existing = read_forecasts(path)
    rows, problems = [], []
    for asset in assets:
        try:
            px = fetch_prices(asset)
        except Exception as exc:  # noqa: BLE001
            problems.append(str(exc))
            continue
        for hz, h in HORIZONS.items():
            tdate, tclose = target_for(now_utc, h)
            dup = [r for r in existing if r["asset"] == asset and r["horizon"] == hz
                   and r["target_date_utc"] == tdate.isoformat()]
            if dup and not allow_duplicate:
                problems.append(f"skip {asset} {hz}: already logged for target {tdate} (run {dup[-1]['run_id']})")
                continue
            m = model_forecast(px["completed"], px["spot"], h, now_utc)
            rows.append({
                "run_id": run_id,
                "run_time_pt": now_pt.isoformat(timespec="seconds"),
                "run_time_utc": now_utc.isoformat(timespec="seconds"),
                "asset": asset, "horizon": hz, "horizon_days": h,
                "target_date_utc": tdate.isoformat(),
                "target_close_utc": tclose.isoformat(timespec="seconds"),
                "spot": f"{px['spot']:.8f}".rstrip("0").rstrip("."),
                "spot_source": px["spot_source"], "history_source": px["history_source"],
                "last_completed_close_date_utc": px["completed"][-1][0].isoformat(),
                "direction": m["direction"],
                "prob_up": f"{m['prob_up']:.4f}",
                "prob_direction": f"{m['prob_direction']:.4f}",
                "predicted_close": f"{m['predicted_close']:.6f}",
                "range_low_1sd": f"{m['range_low_1sd']:.6f}",
                "range_high_1sd": f"{m['range_high_1sd']:.6f}",
                "sigma_horizon": f"{m['sigma_horizon']:.6f}",
                "expected_log_return": f"{m['expected_log_return']:.6f}",
                "tau_days": f"{m['tau_days']:.4f}",
                "daily_vol": f"{m['daily_vol']:.6f}",
                "momentum_daily": f"{m['momentum_daily']:.6f}",
                "meanrev_daily": f"{m['meanrev_daily']:.6f}",
                "baseline_direction": "no change",
                "baseline_prob_up": "0.5000",
                "baseline_predicted_close": f"{px['spot']:.6f}",
                "kalshi_ticker": "", "kalshi_prob_up": "",
                "kalshi_note": "not recorded: Kalshi crypto markets are price-threshold ladders at fixed clock times, not up/down vs spot at the UTC daily close",
                "model_version": MODEL_VERSION,
                "display_only": "yes",
            })
    if rows:
        append_forecasts(rows, path)
    return {"run_id": run_id, "rows": rows, "problems": problems, "path": path}


# ---------------------------------------------------------------- grading
_close_cache = {}


def completed_closes(asset):
    if asset not in _close_cache:
        px = fetch_prices(asset)
        _close_cache[asset] = {d: c for d, c in px["completed"]}
    return _close_cache[asset]


def grade(path=FORECASTS_CSV, record_path=RECORD_CSV, now=None):
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_pt = now_utc.astimezone(PT)
    rows = read_forecasts(path)
    newly, problems = 0, []
    for r in rows:
        if r.get("actual_close"):
            continue
        tclose = datetime.fromisoformat(r["target_close_utc"])
        if tclose > now_utc:
            continue
        try:
            closes = completed_closes(r["asset"])
        except Exception as exc:  # noqa: BLE001
            problems.append(str(exc))
            continue
        tdate = date.fromisoformat(r["target_date_utc"])
        if tdate not in closes:
            problems.append(f"no completed close for {r['asset']} {tdate} yet")
            continue
        actual = closes[tdate]
        spot = float(r["spot"])
        pred = float(r["predicted_close"])
        p_up = float(r["prob_up"])
        if actual > spot:
            actual_dir, y = "up", 1.0
        elif actual < spot:
            actual_dir, y = "down", 0.0
        else:
            actual_dir, y = "flat", None
        if y is None:
            result = "push"
        else:
            result = "hit" if r["direction"] == actual_dir else "miss"
        r["actual_close"] = f"{actual:.8f}".rstrip("0").rstrip(".")
        r["actual_direction"] = actual_dir
        r["result"] = result
        r["abs_error"] = f"{abs(pred - actual):.6f}"
        r["baseline_abs_error"] = f"{abs(spot - actual):.6f}"
        r["pct_error"] = f"{abs(pred - actual) / actual * 100:.4f}"
        if y is None:
            r["brier"] = ""
            r["baseline_brier"] = ""
        else:
            r["brier"] = f"{(p_up - y) ** 2:.4f}"
            r["baseline_brier"] = f"{(0.5 - y) ** 2:.4f}"
        r["graded_at_pt"] = now_pt.isoformat(timespec="seconds")
        newly += 1
    if rows:
        write_forecasts(rows, path)
    summary = summarize(rows, now_pt)
    os.makedirs(os.path.dirname(record_path), exist_ok=True)
    with open(record_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=RECORD_FIELDS)
        w.writeheader()
        for s in summary:
            w.writerow(s)
    return {"newly_graded": newly, "summary": summary, "problems": problems,
            "record_path": record_path, "rows": rows}


def _fmean(vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def _fmt(v, nd=4):
    return "" if v is None else f"{v:.{nd}f}"


def summarize(rows, now_pt):
    groups = {}
    for r in rows:
        groups.setdefault((r["asset"], r["horizon"]), []).append(r)
    order = {a: i for i, a in enumerate(DEFAULT_ASSETS + OPTIONAL_ASSETS)}
    keys = sorted(groups, key=lambda k: (order.get(k[0], 99), HORIZONS.get(k[1], 99)))
    out = []

    def block(label_asset, label_h, rs):
        g = [r for r in rs if r.get("result")]
        wins = sum(1 for r in g if r["result"] == "hit")
        losses = sum(1 for r in g if r["result"] == "miss")
        pushes = sum(1 for r in g if r["result"] == "push")
        briers = [float(r["brier"]) for r in g if r.get("brier")]
        bbriers = [float(r["baseline_brier"]) for r in g if r.get("baseline_brier")]
        mb, mbb = _fmean(briers), _fmean(bbriers)
        kb = [ (float(r["kalshi_prob_up"]) - (1.0 if r["actual_direction"] == "up" else 0.0)) ** 2
               for r in g if r.get("kalshi_prob_up") and r["actual_direction"] in ("up", "down")]
        runs = sorted(r["run_time_pt"] for r in rs)
        return {
            "asset": label_asset, "horizon": label_h,
            "forecasts_logged": len(rs), "graded": len(g), "pending": len(rs) - len(g),
            "wins": wins, "losses": losses, "pushes": pushes,
            "hit_rate": _fmt(wins / (wins + losses) if wins + losses else None),
            "mean_brier": _fmt(mb), "mean_baseline_brier": _fmt(mbb),
            "brier_skill_vs_baseline": _fmt(mbb - mb) if mb is not None and mbb is not None else "",
            "mae": _fmt(_fmean([float(r["abs_error"]) for r in g if r.get("abs_error")]), 6),
            "baseline_mae": _fmt(_fmean([float(r["baseline_abs_error"]) for r in g if r.get("baseline_abs_error")]), 6),
            "kalshi_graded": len(kb), "mean_kalshi_brier": _fmt(_fmean(kb)),
            "first_run_pt": runs[0] if runs else "", "last_run_pt": runs[-1] if runs else "",
            "updated_at_pt": now_pt.isoformat(timespec="seconds"),
        }

    for k in keys:
        out.append(block(k[0], k[1], groups[k]))
    for h in HORIZONS:
        rs = [r for r in rows if r["horizon"] == h]
        if rs:
            out.append(block("ALL", h, rs))
    if rows:
        out.append(block("ALL", "ALL", rows))
    return out


# ---------------------------------------------------------------- Notion rows
NOTION_FIELDS = ["Prediction", "Event", "Predicted Outcome", "Model Probability",
                 "Market Probability", "Run ID", "Run Time", "Model Version", "Date", "Kalshi Ticker"]


def notion_rows(rows):
    """Shape forecast rows like the Notion QISO Runs data source (see export_picks.py)."""
    out = []
    for r in rows:
        hlabel = {"1d": "daily", "7d": "weekly", "30d": "monthly"}[r["horizon"]]
        tclose_pt = datetime.fromisoformat(r["target_close_utc"]).astimezone(PT)
        out.append({
            "Prediction": f"Crypto {r['asset']} {hlabel} ({r['horizon']}): {r['direction']} "
                          f"(target close {r['target_date_utc']} UTC = {tclose_pt.strftime('%Y-%m-%d %H:%M %Z')})",
            "Event": f"{r['asset']}-USD {hlabel} close",
            "Predicted Outcome": (
                f"{r['asset']} {r['direction']} vs spot {fmt_price(r['spot'])} — model P(up) {float(r['prob_up']):.1%}; "
                f"predicted close {fmt_price(r['predicted_close'])}, 1-sd range "
                f"{fmt_price(r['range_low_1sd'])}–{fmt_price(r['range_high_1sd'])}; "
                f"naive baseline no-change {fmt_price(r['baseline_predicted_close'])} at 50%; "
                f"source {r['history_source']}; DISPLAY ONLY, no money"),
            "Model Probability": round(float(r["prob_direction"]), 4),
            "Market Probability": r.get("kalshi_prob_up") or "",
            "Run ID": r["run_id"],
            "Run Time": r["run_time_utc"],
            "Model Version": r["model_version"],
            "Date": int(r["target_date_utc"].replace("-", "")),
            "Kalshi Ticker": r.get("kalshi_ticker") or "",
        })
    return out


def write_notion_csv(rows, run_id, data_dir=DATA_DIR):
    os.makedirs(data_dir, exist_ok=True)
    path = os.path.join(data_dir, f"notion_qiso_runs-{run_id}.csv")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=NOTION_FIELDS)
        w.writeheader()
        for n in notion_rows(rows):
            w.writerow(n)
    return path

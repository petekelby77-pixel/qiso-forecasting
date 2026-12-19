"""Settle a day's QISO picks export (sides, ATS leans, O/U picks) against current ESPN finals.
Usage: .venv/bin/python tuning_v2/settle_today.py [YYYY-MM-DD]   -> tuning_v2/results/settle-<date>.json + .csv
Final scores come from ESPN's public scoreboard (re-pulled here), matched by ESPN event_id. Pushes are excluded from ATS/OU hit rates."""
import json, os, re, sys, datetime as dt
import numpy as np, pandas as pd, requests
from scipy.stats import binomtest
HERE = os.path.dirname(os.path.abspath(__file__)); R = os.path.join(HERE, "results")
day = sys.argv[1] if len(sys.argv) > 1 else dt.date.today().isoformat()
p = pd.read_csv(os.path.join(HERE, "..", "reports", "daily", "picks", f"picks-{day}.csv"))
PATH = {"cfb": "football/college-football", "nfl": "football/nfl", "nba": "basketball/nba", "cbb": "basketball/mens-college-basketball", "nhl": "hockey/nhl"}
fin = {}
for sp in sorted(p.sport.unique()):
    if sp not in PATH: continue
    d = day.replace("-", "")
    for dd in (d, (dt.date.fromisoformat(day) + dt.timedelta(days=1)).strftime("%Y%m%d")):
        prm = {"dates": dd, "limit": 400}
        if sp == "cfb": prm["groups"] = 80
        if sp == "cbb": prm["groups"] = 50
        try:
            j = requests.get(f"https://site.api.espn.com/apis/site/v2/sports/{PATH[sp]}/scoreboard", params=prm, timeout=60).json()
        except Exception as e:
            print("ESPN err", sp, dd, e); continue
        for e in j.get("events", []):
            c = e["competitions"][0]; st = c["status"]["type"]
            cp = {x["homeAway"]: x for x in c["competitors"]}
            fin[str(e["id"])] = dict(state=st["state"], home=int(cp["home"]["score"] or 0), away=int(cp["away"]["score"] or 0))
p["event_id"] = p.event_id.astype(str)
p["state_now"] = p.event_id.map(lambda e: fin.get(e, {}).get("state")); p["h"] = p.event_id.map(lambda e: fin.get(e, {}).get("home")); p["a"] = p.event_id.map(lambda e: fin.get(e, {}).get("away"))
s = p[p.state_now == "post"].copy()
s["margin"] = s.h - s.a; s["total"] = s.h + s.a
s["home_won"] = (s.margin > 0).astype(int)
s["p_model_home"] = s.p_home; 
# market no-vig prob for the pick side -> convert to home prob
s["pick_is_home"] = s.pick == s.home
s["p_mkt_home"] = np.where(s.pick_is_home, s.market_novig_pick, 1 - s.market_novig_pick)
s["pick_won"] = np.where(s.pick_is_home, s.home_won, 1 - s.home_won)
def ci(k, n):
    if n == 0: return [None, None]
    r = binomtest(int(k), int(n)).proportion_ci(0.95, method="wilson"); return [round(r.low, 3), round(r.high, 3)]
out = {"date": day, "pulled_pt": dt.datetime.now().strftime("%Y-%m-%d %H:%M PT"), "by_sport": {}}
for sp, g in s.groupby("sport"):
    r = {"n_final": int(len(g))}
    gg = g.dropna(subset=["p_mkt_home"])
    if len(gg):
        y = gg.home_won
        r["side"] = {"n_with_market": int(len(gg)), "pick_hit": int(gg.pick_won.sum()), "pick_hit_rate": round(float(gg.pick_won.mean()), 3), "ci95": ci(gg.pick_won.sum(), len(gg)),
                     "mean_pick_prob_model": round(float(gg.pick_prob.mean()), 3), "mean_pick_prob_market": round(float(gg.market_novig_pick.mean()), 3),
                     "brier_model": round(float(((gg.p_model_home - y) ** 2).mean()), 4), "brier_market": round(float(((gg.p_mkt_home - y) ** 2).mean()), 4),
                     "market_fav_won": int(((gg.p_mkt_home > .5) == (y == 1)).sum()), "model_fav_won": int(((gg.p_model_home > .5) == (y == 1)).sum())}
        # shrunk v2 prob (cfb w=0.10)
        w = 0.10; lg = lambda x: np.log(np.clip(x, 1e-4, 1 - 1e-4) / (1 - np.clip(x, 1e-4, 1 - 1e-4)))
        pv2 = 1 / (1 + np.exp(-(lg(gg.p_mkt_home) + w * (lg(gg.p_model_home) - lg(gg.p_mkt_home)))))
        r["side"]["brier_v2_w0.10"] = round(float(((pv2 - y) ** 2).mean()), 4)
    # ATS lean
    hit = []
    for _, x in g.iterrows():
        m = re.match(r"^(.*?)\s*([+-]\d+(?:\.\d+)?)$", str(x.ats_lean).strip())
        if not m or pd.isna(x.market_home_spread): continue
        team, line = m.group(1).strip(), float(m.group(2))
        tm = x.margin if team == x.home else -x.margin if team == x.away else None
        if tm is None: continue
        v = tm + line
        hit.append((x.event_id, 0 if v == 0 else (1 if v > 0 else -1), abs(x.model_home_spread - x.market_home_spread) if pd.notna(x.model_home_spread) else np.nan))
    h = pd.DataFrame(hit, columns=["e", "res", "edge"]); hh = h[h.res != 0]
    r["ats_lean"] = {"n": int(len(hh)), "hit": int((hh.res > 0).sum()), "pushes": int((h.res == 0).sum()), "hit_rate": round(float((hh.res > 0).mean()), 3) if len(hh) else None, "ci95": ci((hh.res > 0).sum(), len(hh)),
                     "edge_ge_5_n": int((hh.edge >= 5).sum()), "edge_ge_5_hit": int(((hh.edge >= 5) & (hh.res > 0)).sum())}
    # totals
    t = g.dropna(subset=["market_total"]).copy(); t = t[t.total != t.market_total]
    t["over"] = (t.total > t.market_total).astype(int); t["po"] = t.over_under_pick.astype(str).str.startswith("Over").astype(int)
    t["hit"] = (t.over == t.po).astype(int)
    r["totals"] = {"n": int(len(t)), "hit": int(t.hit.sum()), "hit_rate": round(float(t.hit.mean()), 3) if len(t) else None, "ci95": ci(t.hit.sum(), len(t)),
                   "actual_over_rate": round(float(t.over.mean()), 3) if len(t) else None, "mean_actual_minus_line": round(float((t.total - t.market_total).mean()), 2) if len(t) else None,
                   "by_tier": {k: {"n": int(len(x)), "hit": int(x.hit.sum())} for k, x in t.groupby("ou_tier")},
                   "model_total_mae": round(float((g.model_total - g.total).abs().mean()), 2), "market_total_mae": round(float((g.market_total - g.total).abs().mean()), 2)}
    out["by_sport"][sp] = r
s[["sport", "event_id", "away", "home", "pick", "pick_prob", "market_novig_pick", "market_home_spread", "model_home_spread", "market_total", "model_total", "over_under_pick", "ou_tier", "ats_lean", "a", "h", "margin", "total", "pick_won"]].to_csv(os.path.join(R, f"settle-{day}.csv"), index=False)
json.dump(out, open(os.path.join(R, f"settle-{day}.json"), "w"), indent=1, default=float)
print(json.dumps(out, indent=1, default=float))

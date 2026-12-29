#!/usr/bin/env python3
"""Tuned (v2) view of the QISO picks export. Reads reports/daily/picks/picks-<date>.csv (original, untouched) and writes
picks-v2-<date>.csv with: p_home_v2 (model shrunk toward no-vig market in logit space, w per sport from config), v2_pick, ATS/total policy
(PASS for NFL/CFB: no validated edge), injury status, plus the raw v1 numbers for audit. Flag: config/tuning_v2.json 'enabled' or env QISO_TUNING=off.
Usage: .venv/bin/python tuning_v2/export_picks_v2.py [YYYY-MM-DD]"""
import json, os, sys, datetime as dt
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
cfg = json.load(open(os.path.join(HERE, "config", "tuning_v2.json")))
on = bool(cfg["enabled"] and os.environ.get("QISO_TUNING", "v2").lower() != "off")
day = sys.argv[1] if len(sys.argv) > 1 else dt.date.today().isoformat()
src = os.path.join(ROOT, "reports", "daily", "picks", f"picks-{day}.csv")
p = pd.read_csv(src)
lg = lambda x: np.log(np.clip(x, 1e-4, 1 - 1e-4) / (1 - np.clip(x, 1e-4, 1 - 1e-4)))
ex = lambda z: 1 / (1 + np.exp(-z))
pick_is_home = p.pick == p.home
p["p_mkt_home"] = np.where(pick_is_home, p.market_novig_pick, 1 - p.market_novig_pick)
p["p_mkt_home"] = p.p_mkt_home.where(p.market_novig_pick.notna())
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from qiso.adjusted_edges import home_market
for i, row in p.iterrows():
    if str(row.get("sport")).lower() not in ("soccer", "epl"):
        hm = home_market(row.to_dict())
        if hm is not None:
            p.at[i, "p_mkt_home"] = hm
listed = p.injury_flags.fillna("").astype(str).str.len().gt(0)
inj = p.key_player_out.fillna(False).astype(bool)
w = p.sport.map(cfg["shrink_w_logit"])
w_eff = w.where(~inj, 0.0)
v2 = ex(lg(p.p_mkt_home) + w_eff * (lg(p.p_home) - lg(p.p_mkt_home)))
p["tuning_status"] = np.where(not on, "OFF(v1 passthrough)", np.where(w.isna(), "UNVALIDATED(v1 passthrough)", np.where(p.p_mkt_home.isna(), "NO_MARKET(v1 unshrunk, do not use)", "V2_SHRUNK")))
use = on & w.notna() & p.p_mkt_home.notna()
p["p_home_v2"] = np.where(use, v2, p.p_home)
p["shrink_w_used"] = np.where(use, w_eff, np.nan)
p["v2_pick"] = np.where(p.p_home_v2 >= .5, p.home, p.away); p["v2_pick_prob"] = np.where(p.p_home_v2 >= .5, p.p_home_v2, 1 - p.p_home_v2)
fb = p.sport.isin(["nfl", "cfb"]) & on
p["ats_v2"] = np.where(fb, "PASS (no validated spread edge)", p.ats_lean)
p["ou_v2"] = np.where(fb, "PASS (no validated totals edge)", p.over_under_pick)
p["edge_spread_info"] = (p.model_home_spread - p.market_home_spread).round(2)   # info only: + => model likes AWAY more than market's home spread? (home_spread negative=home fav)
p["edge_total_info"] = (p.model_total - p.market_total).round(2)
p["inj_status"] = np.where(inj, "KEY_PLAYER_OUT(w=0)", np.where(listed, "LISTED(model not injury-adjusted)", np.where(p.sport.isin(["nfl", "cfb"]), "UNCHECKED(model not injury-adjusted)", "n/a")))
p["tuning_version"] = cfg["version"]
cols = ["as_of", "sport", "event_id", "start_pt", "away", "home", "v2_pick", "v2_pick_prob", "p_home_v2", "p_home", "p_mkt_home", "shrink_w_used", "tuning_status", "ats_v2", "ou_v2", "edge_spread_info", "edge_total_info",
        "market_home_spread", "model_home_spread", "market_total", "model_total", "pick", "pick_prob", "over_under_pick", "ou_tier", "ats_lean", "inj_status", "injury_flags", "game_state", "live_score", "tuning_version"]
o = p[cols]
dst = os.path.join(os.path.dirname(src), f"picks-v2-{day}.csv")
o.to_csv(dst, index=False)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from qiso.market_disagree import annotate_v2
annotate_v2(src, dst)
print("wrote", dst, len(o), "rows;", o.tuning_status.value_counts().to_dict())

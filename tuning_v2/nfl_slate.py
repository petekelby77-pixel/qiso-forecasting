#!/usr/bin/env python3
"""Upcoming NFL slate card: QISO-replica (full 1999+ nflverse history) forecast vs closing-style market vs Kalshi public prices + Action Network splits.
Read-only. Usage: .venv/bin/python tuning_v2/nfl_slate.py [YYYY-MM-DD cutoff for games, default today+3]
Outputs results/nfl_slate-<today>.csv and .md . v2 probability = replica model shrunk toward no-vig market in logit space (w=0.05; w=0 if key player out per picks CSV)."""
import json, os, re, sys, datetime as dt
sys.path.insert(0, os.path.dirname(HERE := os.path.dirname(os.path.abspath(__file__))))
import numpy as np, pandas as pd
from scipy.stats import norm
from qiso.features import build_features
from qiso.score_model import COLS, SCORES, fit
D = os.path.join(HERE, "data"); R = os.path.join(HERE, "results")
KT = "/workspace/kalshi-tracker/data/splits"
today = dt.date.today(); cutoff = pd.Timestamp(sys.argv[1]) if len(sys.argv) > 1 else pd.Timestamp(today + dt.timedelta(days=3))
g = pd.read_csv(f"{D}/nfl_games.csv", parse_dates=["date"])
hist = g.dropna(subset=["home_score", "away_score"]).copy(); fx = g[g.home_score.isna() & (g.date >= pd.Timestamp(today)) & (g.date <= cutoff)].copy()
allg = pd.concat([hist, fx.assign(home_score=np.nan, away_score=np.nan)], ignore_index=True)
allg["neutral_site"] = allg.neutral_site.fillna(0).astype(int).astype(bool)
rows = pd.DataFrame(build_features(allg[["sport", "date", "home_team", "away_team", "home_score", "away_score", "neutral_site", "season"]]))
done = rows[rows.home_score.notna()]; fut = rows[rows.home_score.isna()]
m = fit(done); res = done[SCORES].to_numpy() - m.predict(done[COLS]); sd = float(np.std(res[:, 0] - res[:, 1]))
pr = np.maximum(m.predict(fut[COLS]), 0)
fut = fut.assign(mod_margin=pr[:, 0] - pr[:, 1], mod_total=pr.sum(axis=1))
fut = fut.merge(fx[["date", "home_team", "away_team", "game_id", "week", "mkt_margin", "mkt_total", "roof", "div_game"]], on=["date", "home_team", "away_team"])
an = json.load(open(f"{R}/analysis.json"))["nfl"]["market_logit"]; W = 0.05
lg = lambda x: np.log(x / (1 - x)); ex = lambda z: 1 / (1 + np.exp(-z))
fut["p_mkt_home"] = ex(an["intercept"] + an["coef"] * fut.mkt_margin)
fut["p_model_home"] = norm.cdf(fut.mod_margin / sd)
# live QISO picks (v1, trained on only 286 NFL games) for comparison + key-player-out flag
pk = pd.read_csv(f"/workspace/uploaded-system/reports/daily/picks/picks-{today}.csv"); pk = pk[pk.sport == "nfl"]
ABB = {"Arizona Cardinals": "ARI", "Atlanta Falcons": "ATL", "Baltimore Ravens": "BAL", "Buffalo Bills": "BUF", "Carolina Panthers": "CAR", "Chicago Bears": "CHI", "Cincinnati Bengals": "CIN", "Cleveland Browns": "CLE", "Dallas Cowboys": "DAL", "Denver Broncos": "DEN", "Detroit Lions": "DET", "Green Bay Packers": "GB", "Houston Texans": "HOU", "Indianapolis Colts": "IND", "Jacksonville Jaguars": "JAX", "Kansas City Chiefs": "KC", "Las Vegas Raiders": "LV", "Los Angeles Chargers": "LAC", "Los Angeles Rams": "LA", "Miami Dolphins": "MIA", "Minnesota Vikings": "MIN", "New England Patriots": "NE", "New Orleans Saints": "NO", "New York Giants": "NYG", "New York Jets": "NYJ", "Philadelphia Eagles": "PHI", "Pittsburgh Steelers": "PIT", "San Francisco 49ers": "SF", "Seattle Seahawks": "SEA", "Tampa Bay Buccaneers": "TB", "Tennessee Titans": "TEN", "Washington Commanders": "WAS"}
pk = pk.assign(a=pk.away.map(ABB), h=pk.home.map(ABB))
fut = fut.merge(pk[["a", "h", "p_home", "key_player_out", "market_home_spread", "market_total", "market_ml_home", "market_ml_away", "start_pt", "injury_flags"]].rename(columns={"a": "away_team", "h": "home_team", "p_home": "p_home_v1_live", "market_home_spread": "dk_home_spread", "market_total": "dk_total"}), on=["away_team", "home_team"], how="left")
fut["w_used"] = np.where(fut.key_player_out.fillna(False).astype(bool), 0.0, W)
fut["p_home_v2"] = ex(lg(fut.p_mkt_home) + fut.w_used * (lg(fut.p_model_home) - lg(fut.p_mkt_home)))
# Kalshi + AN
kv = pd.read_csv(f"{KT}/kalshi_vol.csv"); kv = kv[kv.ts_utc == kv.ts_utc.max()]; kv = kv[kv.league == "nfl"]
vari = lambda t: {"JAX": ["JAX", "JAC"], "WAS": ["WAS", "WSH"], "LA": ["LA", "LAR"]}.get(t, [t])
def kal(away, home):
    for a in vari(away):
        for h in vari(home):
            e = f"{a}{h}"
            x = kv[kv.event_ticker.str.endswith(e) & kv.event_ticker.str.contains("26NOV")]
            if len(x): return x
    return kv.iloc[:0]
an_g = pd.read_csv(f"{KT}/an_games.csv"); an_s = pd.read_csv(f"{KT}/an_splits.csv")
an_g = an_g[(an_g.league == "nfl") & (an_g.ts_utc == an_g[an_g.league == "nfl"].ts_utc.max())]
an_s = an_s[(an_s.league == "nfl") & (an_s.ts_utc == an_g.ts_utc.max())]
CAN = {"JAC": "JAX", "WSH": "WAS", "LAR": "LA"}
out = []
for _, r in fut.sort_values("date").iterrows():
    k = kal(r.away_team, r.home_team); rec = r.to_dict()
    mid = lambda x: (x.yes_bid + x.yes_ask) / 2
    if len(k):
        ml = k[k.series == "KXNFLGAME"]
        for _, x in ml.iterrows():
            side = "home" if x.ticker.split("-")[-1] in vari(r.home_team) else "away"
            rec[f"kalshi_ml_{side}"] = round(mid(x), 3); rec[f"kalshi_ml_{side}_vol"] = x.volume; rec[f"kalshi_ml_{side}_oi"] = x.open_interest
        fav_home = r.mkt_margin > 0; line = abs(r.mkt_margin)
        sp = k[k.series == "KXNFLSPREAD"].copy(); sp["strike"] = sp.yes_sub_title.str.extract(r"over ([\d.]+)").astype(float); sp["team"] = sp.ticker.str.extract(r"-([A-Z]+)\d+$")
        favcode = r.home_team if fav_home else r.away_team
        sp = sp[sp.team.isin(vari(favcode))]
        if len(sp):
            j = (sp.strike - (line)).abs().idxmin(); x = sp.loc[j]; rec.update(kalshi_spread_strike=f"{favcode} -{x.strike}", kalshi_spread_cover_p=round(mid(x), 3), kalshi_spread_vol=x.volume, kalshi_spread_oi=x.open_interest)
            rec["kalshi_spread_total_vol_all_strikes"] = float(sp.volume.sum()); rec["kalshi_spread_total_oi_all_strikes"] = float(sp.open_interest.sum())
        tt = k[k.series == "KXNFLTOTAL"].copy(); tt["strike"] = tt.yes_sub_title.str.extract(r"Over ([\d.]+)").astype(float)
        if len(tt):
            j = (tt.strike - r.mkt_total).abs().idxmin(); x = tt.loc[j]; rec.update(kalshi_total_strike=x.strike, kalshi_over_p=round(mid(x), 3), kalshi_total_vol=x.volume, kalshi_total_oi=x.open_interest)
            rec["kalshi_total_vol_all_strikes"] = float(tt.volume.sum())
    # AN splits
    a1, h1 = CAN.get(r.away_team, r.away_team), CAN.get(r.home_team, r.home_team)
    gg = an_g[(an_g.away.map(lambda t: CAN.get(t, t)) == a1) & (an_g.home.map(lambda t: CAN.get(t, t)) == h1)]
    if len(gg):
        gid = gg.iloc[0].an_game_id; s = an_s[an_s.an_game_id == gid]; c = s[s.book_id == 15]; o = s[s.book_id == 30]
        def gv(df, mk, sd, col):
            q = df[(df.market == mk) & (df.side == sd)]
            return None if q.empty else q.iloc[0][col]
        rec.update(an_home_spread_line=gv(c, "spread", "home", "line"), an_home_spread_tix=gv(c, "spread", "home", "tickets_pct"), an_home_spread_money=gv(c, "spread", "home", "money_pct"),
                   an_open_home_spread=gv(o, "spread", "home", "line"), an_total_line=gv(c, "total", "over", "line"), an_over_tix=gv(c, "total", "over", "tickets_pct"), an_over_money=gv(c, "total", "over", "money_pct"),
                   an_open_total=gv(o, "total", "over", "line"), an_ml_home_tix=gv(c, "moneyline", "home", "tickets_pct"), an_ml_home_money=gv(c, "moneyline", "home", "money_pct"), an_snapshot_utc=gg.iloc[0].ts_utc)
    out.append(rec)
o = pd.DataFrame(out)
keep = ["date", "week", "away_team", "home_team", "start_pt", "mkt_margin", "mkt_total", "mod_margin", "mod_total", "p_mkt_home", "p_model_home", "p_home_v2", "p_home_v1_live", "w_used", "dk_home_spread", "dk_total", "roof"] + [c for c in o.columns if c.startswith(("kalshi", "an_"))]
o = o[[c for c in keep if c in o.columns]]
fn = os.path.join(R, f"nfl_slate-{today}"); o.to_csv(fn + ".csv", index=False)
pd.set_option("display.width", 250)
print(f"replica trained on {len(done)} completed NFL games (1999-{int(done.season.max())}); sd_margin={sd:.2f}; fixtures={len(o)}")
print(o[["date", "away_team", "home_team", "mkt_margin", "mod_margin", "mkt_total", "mod_total", "p_mkt_home", "p_model_home", "p_home_v2", "p_home_v1_live", "kalshi_ml_home"]].round(3).to_string())

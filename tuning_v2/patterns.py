"""Football-specific pattern checks vs closing lines (key numbers, home favorites, totals/weather, rivalry week, big spreads).
Pure descriptive stats with Wilson 95% CIs; nothing here is used to change probabilities unless stated in the tuning notes.
Writes tuning_v2/results/patterns.json"""
import json, os
import numpy as np, pandas as pd
from scipy.stats import binomtest
HERE = os.path.dirname(os.path.abspath(__file__)); D = os.path.join(HERE, "data"); R = os.path.join(HERE, "results")


def ci(k, n):
    if n == 0: return [None, None]
    r = binomtest(int(k), int(n)).proportion_ci(0.95, method="wilson"); return [round(r.low, 3), round(r.high, 3)]


def rate(k, n): return {"n": int(n), "k": int(k), "rate": round(k / n, 3) if n else None, "ci95": ci(k, n)}


out = {}
n = pd.read_csv(f"{D}/nfl_games.csv", parse_dates=["date"]).dropna(subset=["home_score", "mkt_margin"])
n["margin"] = n.home_score - n.away_score; n["total"] = n.home_score + n.away_score
n["ats"] = np.sign(n.margin - n.mkt_margin)   # +1 home covers
n["tot_res"] = n.total - n.mkt_total
c = pd.read_csv(f"{D}/cfb_games.csv", parse_dates=["date"]).dropna(subset=["home_score", "mkt_margin"])
c = c[c.fbs_both == True].copy()
c["margin"] = c.home_score - c.away_score; c["total"] = c.home_score + c.away_score
c["ats"] = np.sign(c.margin - c.mkt_margin); c["tot_res"] = c.total - c.mkt_total
c23 = c[c.season >= 2023]


def fav_table(df, spreads, label=""):
    """Favorite perspective: fav side covers, push, by exact closing spread (fav's points)."""
    rows = []
    for s in spreads:
        x = df[df.mkt_margin.abs() == s]
        if len(x) == 0: continue
        fav_cover = np.where(x.mkt_margin > 0, x.ats > 0, x.ats < 0)
        push = (x.ats == 0).sum()
        k = int(fav_cover.sum()); nn = len(x) - push
        rows.append({"fav_spread": s, "n_games": int(len(x)), "pushes": int(push), "push_rate": round(push / len(x), 3), "fav_cover_ex_push": rate(k, nn)})
    return rows


out["nfl_key_numbers"] = {
    "final_margin_abs_freq_n": int(len(n)),
    "abs_margin_freq": {str(k): round(float((n.margin.abs() == k).mean()), 4) for k in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 14)},
    "fav_by_spread_1999_2026": fav_table(n, [1, 1.5, 2, 2.5, 3, 3.5, 4, 5.5, 6, 6.5, 7, 7.5, 9.5, 10, 10.5, 13.5, 14], "nfl"),
}
# aggregated: fav at -3 exactly vs -2.5 / -3.5 ; -7 vs -6.5/-7.5 using all years and post-2015 (after PAT change)
for lo, hi, lab in ((2015, 2026, "2015_2026"),):
    out["nfl_key_numbers"]["post_pat_change_" + lab] = fav_table(n[n.season.between(lo, hi)], [2.5, 3, 3.5, 6.5, 7, 7.5], "nfl")
# home favorites / dogs
hf = n[n.mkt_margin > 0]; hd = n[n.mkt_margin < 0]
def cov_rate(df, side):  # side 'home' or 'away'
    x = df[df.ats != 0]; k = (x.ats > 0).sum() if side == "home" else (x.ats < 0).sum(); return rate(k, len(x))
out["nfl_home_fav_dog_ats"] = {"home_fav_covers_all": cov_rate(hf, "home"), "home_dog_covers_all": cov_rate(hd, "home"),
    "home_fav_covers_2015_2026": cov_rate(hf[hf.season >= 2015], "home"), "home_dog_covers_2015_2026": cov_rate(hd[hd.season >= 2015], "home"),
    "home_fav_covers_2023_2026": cov_rate(hf[hf.season >= 2023], "home"), "home_dog_covers_2023_2026": cov_rate(hd[hd.season >= 2023], "home"),
    "home_win_rate_when_home_fav_2015_2026": rate(((hf.margin > 0)[hf.season >= 2015]).sum(), (hf.season >= 2015).sum()),
    "dogs_getting_7plus_cover": cov_rate(n[n.mkt_margin.abs() >= 7].assign(ats=lambda d: np.where(d.mkt_margin > 0, -d.ats, d.ats)), "home")}
# NFL totals: weather / roof / division / total level
def under_rate(df):
    x = df[df.tot_res != 0]; return {**rate((x.tot_res < 0).sum(), len(x)), "mean_total_minus_line": round(float(x.tot_res.mean()), 2) if len(x) else None}
w = n[n.season >= 2006]
outdoors = w[w.roof == "outdoors"]
out["nfl_totals_context_2006_2026"] = {
    "all": under_rate(w), "dome_or_closed": under_rate(w[w.roof.isin(["dome", "closed"])]), "outdoors": under_rate(outdoors),
    "outdoors_wind_ge15": under_rate(outdoors[outdoors.wind >= 15]), "outdoors_wind_ge20": under_rate(outdoors[outdoors.wind >= 20]),
    "outdoors_wind_lt10": under_rate(outdoors[outdoors.wind < 10]),
    "outdoors_temp_le32": under_rate(outdoors[outdoors.temp <= 32]), "outdoors_temp_ge75": under_rate(outdoors[outdoors.temp >= 75]),
    "division_games": under_rate(w[w.div_game == 1]), "non_division": under_rate(w[w.div_game == 0]),
    "line_le38": under_rate(w[w.mkt_total <= 38]), "line_ge50": under_rate(w[w.mkt_total >= 50]),
    "reg_season_weeks_12_13": under_rate(w[(w.game_type == "REG") & w.week.isin([12, 13])]),
    "wind_ge15_since_2018": under_rate(outdoors[(outdoors.wind >= 15) & (outdoors.season >= 2018)]),
}
# CFB
out["cfb_key_numbers_2023_2026"] = {"abs_margin_freq": {str(k): round(float((c23.margin.abs() == k).mean()), 4) for k in (1, 2, 3, 4, 7, 10, 14)}, "n": int(len(c23)),
    "fav_by_spread": fav_table(c23, [2.5, 3, 3.5, 6.5, 7, 7.5, 9.5, 10, 10.5, 13.5, 14, 14.5]),}
chf = c23[c23.mkt_margin > 0]; chd = c23[c23.mkt_margin < 0]
out["cfb_home_fav_dog_ats_2023_2026"] = {"home_fav_covers": cov_rate(chf, "home"), "home_dog_covers": cov_rate(chd, "home"),
    "by_season_home_fav": {int(s): cov_rate(chf[chf.season == s], "home") for s in sorted(chf.season.unique())}}
def fav_cover(df):
    x = df[df.ats != 0]; fav = np.where(x.mkt_margin > 0, x.ats > 0, x.ats < 0); return rate(fav.sum(), len(x))
out["cfb_big_spreads_fav_cover_2023_2026"] = {lab: fav_cover(c23[(c23.mkt_margin.abs() >= lo) & (c23.mkt_margin.abs() < hi)]) for lab, lo, hi in
    (("0-3", 0, 3.01), ("3.5-7", 3.01, 7.01), ("7.5-14", 7.01, 14.01), ("14.5-21", 14.01, 21.01), ("21.5-28", 21.01, 28.01), ("28.5+", 28.01, 99))}
out["cfb_totals_context_2023_2026"] = {"all": under_rate(c23),
    "line_ge60": under_rate(c23[c23.mkt_total >= 60]), "line_le45": under_rate(c23[c23.mkt_total <= 45]), "line_50_59": under_rate(c23[(c23.mkt_total >= 50) & (c23.mkt_total < 60)]),
    "by_season": {int(s): under_rate(c23[c23.season == s]) for s in sorted(c23.season.unique())}}
# rivalry week: CFBD week 13 (Thanksgiving weekend) vs other regular-season weeks 2-12
cr = c23[c23.season_type == "regular"]
out["cfb_rivalry_week_13_vs_rest"] = {"week13": under_rate(cr[cr.week == 13]), "weeks2_12": under_rate(cr[cr.week.between(2, 12)]),
    "week13_by_season": {int(s): under_rate(cr[(cr.week == 13) & (cr.season == s)]) for s in sorted(cr.season.unique())},
    "week13_fav_cover": fav_cover(cr[cr.week == 13]), "weeks2_12_fav_cover": fav_cover(cr[cr.week.between(2, 12)])}
# conference vs non-conf totals
out["cfb_totals_conf_vs_nonconf_2023_2026"] = {"conference": under_rate(c23[c23.conference_game == True]), "non_conference": under_rate(c23[c23.conference_game == False])}
json.dump(out, open(f"{R}/patterns.json", "w"), indent=1, default=float)
def p(k, v):
    print(k, json.dumps(v)[:1500])
for k in out: p(k, out[k])

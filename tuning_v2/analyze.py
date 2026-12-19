"""Out-of-sample analysis of the QISO-replica vs closing market for NFL and CFB (sides, spreads, totals) + football-specific patterns.
Reads tuning_v2/data/<sport>_wf.csv (walk-forward) and *_games.csv. Writes tuning_v2/results/analysis.json."""
import json, os, sys
import numpy as np, pandas as pd
from scipy.stats import norm, binomtest
from scipy.special import expit, logit
from sklearn.linear_model import LogisticRegression
HERE = os.path.dirname(os.path.abspath(__file__)); D = os.path.join(HERE, "data"); R = os.path.join(HERE, "results")
PER = {"nfl": {"tune": (2003, 2019), "valid": (2020, 2022), "holdout": (2023, 2026)},
       "cfb": {"tune": (2014, 2024), "valid": (2025, 2025), "holdout": (2026, 2026)}}
out = {}


def period(sport, s):
    for k, (a, b) in PER[sport].items():
        if a <= s <= b:
            return k
    return None


def ci(k, n):
    if n == 0:
        return [None, None]
    r = binomtest(int(k), int(n)).proportion_ci(0.95, method="wilson")
    return [round(r.low, 3), round(r.high, 3)]


def ll(y, p):
    p = np.clip(p, 1e-6, 1 - 1e-6); return float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())


def brier(y, p): return float(((p - y) ** 2).mean())


def load(sport):
    w = pd.read_csv(f"{D}/{sport}_wf.csv", parse_dates=["date"])
    w["period"] = w.season.map(lambda s: period(sport, s))
    w["margin"] = w.home_score - w.away_score; w["total"] = w.home_score + w.away_score
    return w


for sport in ("nfl", "cfb"):
    w = load(sport)
    res = {}
    # CFB: FBS-vs-FBS only for market comparisons (what Kalshi lists)
    mk = w.dropna(subset=["mkt_margin"]).copy()
    if sport == "cfb":
        mk = mk[mk.fbs_both == True]
    mk = mk[mk.margin != 0].copy()
    mk["y"] = (mk.margin > 0).astype(int)
    tune = mk[mk.period == "tune"]
    lr = LogisticRegression(C=1e6).fit(tune[["mkt_margin"]], tune.y)
    res["market_logit"] = {"coef": float(lr.coef_[0][0]), "intercept": float(lr.intercept_[0]), "fit_n": int(len(tune))}
    mk["p_mkt"] = lr.predict_proba(mk[["mkt_margin"]])[:, 1]
    mk["p_mod"] = norm.cdf(mk.mod_margin / mk.sd_margin)
    mk["edge_m"] = mk.mod_margin - mk.mkt_margin  # + => model likes home more than market
    # ---- calibration / Brier
    def pr(df):
        return {"n": int(len(df)), "brier_model": round(brier(df.y, df.p_mod), 5), "brier_market": round(brier(df.y, df.p_mkt), 5),
                "brier_model_minus_market": round(brier(df.y, df.p_mod) - brier(df.y, df.p_mkt), 5),
                "logloss_model": round(ll(df.y, df.p_mod), 5), "logloss_market": round(ll(df.y, df.p_mkt), 5),
                "acc_model": round(float(((df.p_mod > .5) == df.y).mean()), 4), "acc_market": round(float(((df.p_mkt > .5) == df.y).mean()), 4),
                "mae_margin_model": round(float((df.mod_margin - df.margin).abs().mean()), 3),
                "mae_margin_market": round(float((df.mkt_margin - df.margin).abs().mean()), 3)}
    res["side_metrics"] = {k: pr(mk[mk.period == k]) for k in ("tune", "valid", "holdout")}
    # ---- shrink weight (logit space): p' = expit(logit(pm) + w*(logit(pmod)-logit(pm)))
    def blend(df, wt):
        return expit(logit(df.p_mkt) + wt * (logit(np.clip(df.p_mod, 1e-4, 1 - 1e-4)) - logit(df.p_mkt)))
    fit = mk[mk.period.isin(["tune", "valid"])]
    grid = np.round(np.arange(0, 1.0001, 0.05), 2)
    sc = {float(g): ll(fit.y, blend(fit, g)) for g in grid}
    wbest = min(sc, key=sc.get)
    res["shrink"] = {"grid_logloss_tune_valid": {str(k): round(v, 5) for k, v in sc.items() if k in (0, 0.1, 0.2, 0.3, 0.5, 0.75, 1.0)},
                     "w_best_tune_valid": wbest, "fit_n": int(len(fit))}
    for lab, wt in (("w0_market_only", 0.0), ("w_best", wbest), ("w1_raw_model", 1.0)):
        res["shrink"][lab] = {k: {"brier": round(brier(mk[mk.period == k].y, blend(mk[mk.period == k], wt)), 5),
                                  "logloss": round(ll(mk[mk.period == k].y, blend(mk[mk.period == k], wt)), 5)} for k in ("tune", "valid", "holdout")}
    # calibration table of raw model vs market in holdout+valid combined (deciles of p_mod)
    oo = mk[mk.period.isin(["valid", "holdout"])].copy()
    oo["bin"] = pd.cut(oo.p_mod, [0, .1, .2, .3, .4, .5, .6, .7, .8, .9, 1.0])
    res["calibration_oos_valid_holdout"] = [{"bin": str(b), "n": int(len(g)), "model_mean": round(g.p_mod.mean(), 3), "market_mean": round(g.p_mkt.mean(), 3), "observed": round(g.y.mean(), 3)}
                                            for b, g in oo.groupby("bin", observed=True)]
    # ---- ATS on disagreement. home covers iff margin > mkt_margin ; push if equal
    a = mk.copy(); a["cov"] = np.sign(a.margin - a.mkt_margin)  # +1 home covers, -1 away covers, 0 push
    a = a[a["cov"] != 0].copy()
    a["pick_home"] = a.edge_m > 0
    a["hit"] = ((a["cov"] > 0) == a.pick_home).astype(int)
    a["abs_edge"] = a.edge_m.abs()
    cuts = [0, 1, 2, 3, 4, 6, 8, 100]
    ats = {}
    for k in ("tune", "valid", "holdout"):
        d = a[a.period == k]; rows = []
        for lo, hi in zip(cuts[:-1], cuts[1:]):
            x = d[(d.abs_edge >= lo) & (d.abs_edge < hi)]
            rows.append({"edge_pts": f"{lo}-{hi}", "n": int(len(x)), "hit": round(float(x.hit.mean()), 3) if len(x) else None, "ci95": ci(x.hit.sum(), len(x))})
        ats[k] = rows
        big = d[d.abs_edge >= 3]
        ats[k + "_edge>=3"] = {"n": int(len(big)), "hit": round(float(big.hit.mean()), 3) if len(big) else None, "ci95": ci(big.hit.sum(), len(big)),
                              "roi_flat_-110": round(float((big.hit * (100 / 110) - (1 - big.hit)).mean()), 3) if len(big) else None}
    res["ats_by_edge"] = ats
    # margin blend: line' = mkt + w*(mod-mkt): MAE vs actual margin (does the model add info to the closing line?)
    b = mk.copy()
    res["margin_blend_mae"] = {k: {str(wt): round(float((b[b.period == k].mkt_margin + wt * b[b.period == k].edge_m - b[b.period == k].margin).abs().mean()), 3)
                                   for wt in (0, 0.1, 0.2, 0.3, 0.5, 1.0)} for k in ("tune", "valid", "holdout")}
    # OLS slope: actual margin ~ mkt_margin + edge_m (coef on edge_m = how much of model disagreement is real)
    import numpy.linalg as la
    sl = {}
    for k in ("tune", "valid", "holdout"):
        d = mk[mk.period == k]
        X = np.c_[np.ones(len(d)), d.mkt_margin, d.edge_m]; beta, *_ = la.lstsq(X, d.margin, rcond=None)
        resid = d.margin - X @ beta; se = np.sqrt(np.diag(la.inv(X.T @ X)) * resid.var(ddof=3))
        sl[k] = {"n": int(len(d)), "coef_mkt_margin": round(float(beta[1]), 3), "coef_model_minus_market": round(float(beta[2]), 3), "se_model_minus_market": round(float(se[2]), 3)}
    res["margin_regression"] = sl
    # ---- totals
    t = w.dropna(subset=["mkt_total"]).copy()
    if sport == "cfb":
        t = t[t.fbs_both == True]
    t = t[t.total != t.mkt_total].copy()
    t["edge_t"] = t.mod_total - t.mkt_total
    t["over"] = (t.total > t.mkt_total).astype(int)
    t["pick_over"] = t.edge_t > 0
    t["hit"] = (t.over == t.pick_over.astype(int)).astype(int)
    t["abs_edge"] = t.edge_t.abs()
    tcuts = [0, 1, 2, 3, 4, 6, 8, 100]
    tot = {}
    for k in ("tune", "valid", "holdout"):
        d = t[t.period == k]
        if sport == "cfb" and k == "tune":
            d = d  # includes 2014-2022 sparse lines + 2023-24
        rows = []
        for lo, hi in zip(tcuts[:-1], tcuts[1:]):
            x = d[(d.abs_edge >= lo) & (d.abs_edge < hi)]
            rows.append({"edge_pts": f"{lo}-{hi}", "n": int(len(x)), "hit": round(float(x.hit.mean()), 3) if len(x) else None, "ci95": ci(x.hit.sum(), len(x))})
        tot[k] = rows
        for thr in (4, 6):
            big = d[d.abs_edge >= thr]
            tot[f"{k}_edge>={thr}"] = {"n": int(len(big)), "hit": round(float(big.hit.mean()), 3) if len(big) else None, "ci95": ci(big.hit.sum(), len(big)),
                                      "over_picks_hit": round(float(big[big.pick_over].hit.mean()), 3) if big.pick_over.any() else None, "n_over_picks": int(big.pick_over.sum()),
                                      "under_picks_hit": round(float(big[~big.pick_over].hit.mean()), 3) if (~big.pick_over).any() else None, "n_under_picks": int((~big.pick_over).sum())}
        tot[f"{k}_overall_over_rate"] = {"n": int(len(d)), "over_rate": round(float(d.over.mean()), 3), "ci95": ci(d.over.sum(), len(d)),
                                          "mean_actual_minus_line": round(float((d.total - d.mkt_total).mean()), 2)}
    res["totals_by_edge"] = tot
    sl = {}
    for k in ("tune", "valid", "holdout"):
        d = t[t.period == k]
        if len(d) < 50: continue
        X = np.c_[np.ones(len(d)), d.edge_t]; beta, *_ = la.lstsq(X, d.total - d.mkt_total, rcond=None)
        resid = (d.total - d.mkt_total) - X @ beta; se = np.sqrt(np.diag(la.inv(X.T @ X)) * resid.var(ddof=2))
        sl[k] = {"n": int(len(d)), "coef_model_total_minus_line": round(float(beta[1]), 3), "se": round(float(se[1]), 3)}
    res["totals_regression"] = sl
    out[sport] = res
    mk.to_csv(f"{D}/{sport}_side_eval.csv", index=False); t.to_csv(f"{D}/{sport}_total_eval.csv", index=False)

json.dump(out, open(f"{R}/analysis.json", "w"), indent=1, default=float)
for s, r in out.items():
    print("=====", s)
    print("market logit", r["market_logit"]); print("side", json.dumps(r["side_metrics"])); print("shrink", json.dumps({k: v for k, v in r["shrink"].items()}))
    print("regr", r["margin_regression"]); print("mae blend", r["margin_blend_mae"])
    print("ATS>=3", {k: r["ats_by_edge"][k] for k in r["ats_by_edge"] if "edge>=3" in k})
    print("TOT>=4", {k: v for k, v in r["totals_by_edge"].items() if "edge>=4" in k or "over_rate" in k}); print("tot regr", r["totals_regression"])

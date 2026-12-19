"""Walk-forward replica of the QISO v11 score model (Elo + last-5 form + rest -> Ridge(alpha=20) on [home,away] score)
for NFL and CFB, refit on all prior games before each (season, week) block. Uses qiso.features.build_features and
qiso.score_model.COLS/fit unchanged (imported, not modified). Writes tuning_v2/data/<sport>_wf.csv.
Leakage control: features use only games on earlier dates; each block's model is fit on games dated before the block start."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np, pandas as pd
from qiso.features import build_features
from qiso.score_model import COLS, SCORES, fit
HERE = os.path.dirname(os.path.abspath(__file__)); D = os.path.join(HERE, "data")


def run(sport, first_test_season, min_train=300):
    g = pd.read_csv(f"{D}/{sport}_games.csv", parse_dates=["date"])
    g = g.dropna(subset=["home_score", "away_score"]).copy()
    g["neutral_site"] = g.neutral_site.astype(int).astype(bool)
    g["_key"] = np.arange(len(g))
    base = g[["sport", "date", "home_team", "away_team", "home_score", "away_score", "neutral_site", "season", "_key"]].copy()
    # build_features drops extra columns, so we merge back on (date,home,away) order via a key list
    rows = pd.DataFrame(build_features(base.drop(columns="_key")))
    rows = rows.merge(g[["date", "home_team", "away_team", "game_id", "week", "mkt_margin", "mkt_total", "fbs_both"]],
                      on=["date", "home_team", "away_team"], how="left")
    rows = rows.sort_values(["date", "game_id"]).reset_index(drop=True)
    out = []
    test = rows[rows.season >= first_test_season]
    blocks = test.groupby(["season", "week"], sort=True)
    for (season, week), blk in blocks:
        start = blk.date.min()
        train = rows[rows.date < start]
        if len(train) < min_train:
            continue
        m = fit(train)
        pred = np.maximum(m.predict(blk[COLS]), 0)
        resid = train[SCORES].to_numpy() - m.predict(train[COLS])
        sd_m = float(np.std(resid[:, 0] - resid[:, 1]))
        sd_t = float(np.std(resid.sum(axis=1)))
        o = blk[["date", "season", "week", "game_id", "home_team", "away_team", "home_score", "away_score", "mkt_margin", "mkt_total", "fbs_both", "elo_diff"]].copy()
        o["mod_margin"] = pred[:, 0] - pred[:, 1]; o["mod_total"] = pred.sum(axis=1)
        o["sd_margin"] = sd_m; o["sd_total"] = sd_t; o["n_train"] = len(train)
        out.append(o)
    r = pd.concat(out)
    r.to_csv(f"{D}/{sport}_wf.csv", index=False)
    print(sport, len(r), "test games", r.season.min(), "-", r.season.max(), "| sd_margin", round(r.sd_margin.mean(), 2))


if __name__ == "__main__":
    run("nfl", 2003)
    run("cfb", 2014)

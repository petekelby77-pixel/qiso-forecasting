"""Build NFL + CFB game tables (scores + closing market lines) for the v2 tuning backtest.
Inputs (read-only): /workspace/sports-prediction/historical/{nfl_games.csv, cfb_schedules_*.csv.gz, cfb_betting_*.csv}
Output: tuning_v2/data/{nfl,cfb}_games.csv  columns: sport,game_id,date,season,week,home_team,away_team,home_score,away_score,
        neutral_site,mkt_margin (home margin implied by closing spread, + = home favored),mkt_total,fbs_both,extra cols."""
import glob, os
import pandas as pd
H = "/workspace/sports-prediction/historical"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"); os.makedirs(OUT, exist_ok=True)

n = pd.read_csv(f"{H}/nfl_games.csv")
n = n.assign(sport="nfl", date=pd.to_datetime(n.gameday), neutral_site=(n.location == "Neutral").astype(int),
             mkt_margin=n.spread_line, mkt_total=n.total_line, fbs_both=True, game_id=n.game_id)
n = n[["sport", "game_id", "date", "season", "week", "game_type", "home_team", "away_team", "home_score", "away_score", "neutral_site",
       "mkt_margin", "mkt_total", "fbs_both", "roof", "temp", "wind", "div_game", "home_rest", "away_rest"]]
n.to_csv(f"{OUT}/nfl_games.csv", index=False)

s = pd.concat([pd.read_csv(f, low_memory=False) for f in sorted(glob.glob(f"{H}/cfb_schedules_*.csv.gz"))])
b = pd.concat([pd.read_csv(f) for f in sorted(glob.glob(f"{H}/cfb_betting_*.csv"))])
b = b.drop_duplicates("game_id")
g = s.drop_duplicates("game_id").merge(b[["game_id", "game_spread", "over_under", "home_team_spread", "game_spread_available"]], on="game_id", how="left")
g["date"] = pd.to_datetime(g.start_date, utc=True, errors="coerce").dt.tz_convert("America/Los_Angeles").dt.tz_localize(None).dt.normalize()
spread_ok = g.game_spread_available.fillna(False).astype(bool) & g.home_team_spread.notna()
g["mkt_margin"] = (-g.home_team_spread).where(spread_ok)
g["mkt_total"] = g.over_under
g["fbs_both"] = (g.home_division == "fbs") & (g.away_division == "fbs")
g["sport"] = "cfb"
g = g.rename(columns={"home_points": "home_score", "away_points": "away_score"})
g["neutral_site"] = g.neutral_site.fillna(False).astype(int)
g["home_team"] = g.home_team.astype(str); g["away_team"] = g.away_team.astype(str)
g = g[["sport", "game_id", "date", "season", "week", "season_type", "home_team", "away_team", "home_score", "away_score", "neutral_site",
       "mkt_margin", "mkt_total", "fbs_both", "conference_game", "completed", "home_rank", "away_rank", "notes"]]
g = g.dropna(subset=["date"]).sort_values(["date", "game_id"])
g.to_csv(f"{OUT}/cfb_games.csv", index=False)
for name, d in (("nfl", n), ("cfb", g)):
    done = d.dropna(subset=["home_score", "away_score"])
    print(name, len(d), "rows;", len(done), "completed;", done.mkt_margin.notna().sum(), "with spread;", done.mkt_total.notna().sum(), "with total;",
          "seasons", int(d.season.min()), "-", int(d.season.max()))

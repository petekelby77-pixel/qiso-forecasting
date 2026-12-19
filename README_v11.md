# QISO v11

QISO projects final scores, home spreads, totals, 80% score-residual intervals, and outcome probabilities for NFL, NBA, NHL, men’s Division I college basketball, FBS college football, and English Premier League soccer. Soccer includes draws. The baseline uses chronological Elo, last-five scoring form, and rest. The score forecast uses ridge regression and paired residuals from a prior calibration segment. All games on the same calendar date are treated as a batch.

## Run from the included archives

```sh
python -m pip install -r requirements.txt
python -m pytest -q
python prepare_qiso_history.py
python daily_qiso.py --as-of 2026-11-23 --output reports/local
```

The JSON and HTML reports contain source recency, selected fixtures, holdout accuracy, calibration, spread and total error, and log loss against a training-frequency baseline. The bundled report uses 12,320 holdout games across six leagues. The original historical report uses the six longer archives. The separate complete-slate report combines recorded NFL and college football fixtures with ESPN results and fixtures for NBA, NHL, men’s college basketball, and EPL. Its NBA, NHL, and college basketball history is short and its metrics are more variable. Both reports use the November 23, 2026 Pacific date.

```sh
python assemble_live_replay.py
python daily_qiso.py --as-of 2026-11-23 --history data/live_replay --output reports/snapshot
```

## Refresh and schedule

The workflow in `.github/workflows/qiso-daily.yml` starts each league independently, retrieves ESPN scoreboard history and upcoming fixtures, and produces dated JSON and HTML artifacts. Its trigger is 16:35 UTC. The first run bootstraps 430 days of scoreboard data, and successive runs reuse cached history while refreshing the latest seven days and the forecast window. The workflow has been packaged for deployment. It has yet to run on GitHub. Local ESPN captures were used for the complete-slate report. Use the commands below on a network-enabled machine.

```sh
python refresh_qiso.py --sport nba --as-of 2026-11-23 --output data/espn_cache
python daily_qiso.py --sports nba --as-of 2026-11-23 --history data/espn_cache
```

ESPN cache teams are keyed by ESPN IDs. The frozen archives use their own source IDs. Keep history and fixtures in the same identifier system. To import another compatible archive, use a CSV per league with columns `event_id,date,sport,home_team,away_team,home_score,away_score,neutral_site`. Fixture scores must be blank and market quoting also needs a timezone-aware `start_utc`. Dates are Pacific calendar dates for the ESPN cache.

## Market snapshots and simulated results

Copy `config/contracts.example.json` to `config/contracts.json` and fill in reviewed mappings for the games you want to track. Event and team IDs appear in the JSON forecast. Polymarket takes the outcome token ID and Kalshi takes a market ticker with a YES or NO side. Verify that the contract selections and platform rules agree with the full-game settlement mappings in `qiso/quotes.py`. Supply a verified fee estimate in dollars per contract. Use null when fees are unavailable. That records the raw ask and suppresses the research flag. The runner only collects quotes before verified kickoff and requires an available ask for at least one contract. Automatic contract discovery and scheduled deployment are pending. The live November 23 smoke report records quotes for a manually matched NFL game, including its 50-cent tie payout rules.

The screen requires a minimum five-percentage-point gap above ask plus fees and holdout log loss below the league baseline. It flags winner and draw contracts only. Half-point spread and total comparisons are informational pending price-based validation. Fees, liquidity beyond the recorded depth, simultaneous fills, model drift, correlated outcomes, and exchange-specific void rules can affect real results.

Run the settlement report over saved snapshots and updated source scores.

```sh
python settle_qiso.py --history data/espn_cache --as-of 2026-11-24
```

It uses the first flagged quote per contract with a simulated one-unit cost and the last later pregame ask if recorded. This is a score-based settlement simulation. Archived closing prices and simulated fills have yet to be verified against exchange records. No betting edge has been demonstrated.

## Research snapshots

| League | Included source | Historical coverage |
|---|---|---|
| NFL | [nflverse games](https://github.com/nflverse/nfldata/blob/master/data/games.csv), blob `d836d8c143accb274d6543d2f83b7ddec1805d4b` | 1999 through November 2026, partial current season |
| NBA | [Br04490 Games.csv](https://github.com/Br04490/NBA-DATASET/blob/main/Games.csv), blob `89efa3dd3f40240f11ade0b5c70764f7154bb7e4` | NBA regular season, postseason, and play-in from October 2018 through the December 2025 extract |
| NHL | [NHLdata schedule](https://github.com/natedoggzCD/NHLdata/blob/main/nhl_20242025_schedule.csv), blob `6e52b62385c7584f1f0997c3686d773aaf9e3734` | 2024–25 regular season games present in the source |
| Men’s CBB | [kaggleNCAA game results](https://github.com/zachmayer/kaggleNCAA/blob/main/inst/kaggle_data/RegularSeasonCompactResults.csv) | 2015–2019 regular seasons. Dates use the Kaggle DayNum scale and the day 154 final dates |
| FBS CFB | [cfbfastR schedules](https://github.com/sportsdataverse/cfbfastR-data/tree/main/schedules/csv) | 2024–2026, partial current season, games involving an FBS team |
| EPL | [football-datasets](https://github.com/datasets/football-datasets/tree/main/datasets/premier-league) | 2023–24 through 2025–26 |

Available features are those produced from dated scores, Elo, form, and rest. KenPom/Four Factors, lineup and injury data, goalies, expected goals, weather, football EPA, and play-by-play efficiency still need dated historical and pregame sources to validate their effect. The legacy v10 NFL win-only entry point and reports are also included.

### Manual closing benchmark proxies (2026-11-26)
Pass `--sportsbook-snapshot PATH` to daily_qiso.py with multiple timestamped two-sided observations. The report includes `sportsbook_closing_proxies`: earliest paired observation versus latest paired observation within 15 minutes before kickoff, same provider/event/market/line/start. This is market probability movement, not verified execution CLV or ROI. Missing pairs or changed lines are excluded. Run `python -m pytest -q` to reproduce regression tests.

# QISO v11

> **Operating the system day to day:** see [OPERATIONS.md](OPERATIONS.md) — one command, `./run_daily.sh`.

See [the v11 guide](README_v11.md) for the six-league score model, live scoreboards, market quotes, and daily workflows. The sections below cover the legacy NFL and offline research commands.


The NFL pipeline was run on 7,422 completed non-tied games from September 1999 through November 22, 2026. Season 1999 was used for warm-up. Open `reports/nflverse_multiseason/dashboard/dashboard.html` for the chronological evaluation and `reports/nflverse_multiseason/season_metrics.csv` for season-level results. The 2026 season is partial.

The bundled `data/nflverse_games_core.csv` contains the first 12 columns from [nflverse’s games archive](https://github.com/nflverse/nfldata/blob/master/data/games.csv), retrieved using Git blob `d836d8c143accb274d6543d2f83b7ddec1805d4b`. The normalization provenance records the checksum of this local extract.

## Run the NFL forecast

```bash
python forecast_nfl.py --input data/nflverse_games_core.csv --as-of 2026-11-23 --output reports/daily/upcoming_nfl.csv
```

Omit `--input` on an internet-connected computer to fetch the current nflverse schedule. The forecast uses completed games before the specified calendar date and produces win probabilities for unplayed fixtures in the following seven-day window. Spreads, totals, injury adjustments, market prices, and verified betting edge remain outside this NFL release. NBA, NHL, college basketball, college football, and full soccer forecasting remain unverified. The daily NFL GitHub Actions workflow is included and awaits deployment.

## Install and run

```bash
python -m pip install -r requirements.txt
python -m pytest -q
python backtest_v8.py --input data/nfl_1999_real_excerpt.csv --output reports/v8_real_excerpt --min-train 30
```

Open `reports/v8_real_excerpt/dashboard/dashboard.html`. This is **one historical NFL season**, 63 manually transcribed games, not a multi-season study. The transcription has not been independently audited.

## Full real multi-season NFL backtest (internet-enabled computer)

```bash
python ingest_v8.py --source nflverse --output data/nfl_full.csv
python backtest_v8.py --input data/nfl_full.csv --output reports/nfl_multiseason --min-train 100
```

`reports/nfl_multiseason/season_metrics.csv` includes each later season separately. The first season is warm-up. Season-by-season test probabilities are computed sequentially from past games, not with the future season's outcomes. The program produces `predictions_by_season.csv`, `season_metrics.csv`, `run_manifest.json`, and an offline dashboard. Inspect the provenance JSON and source data before interpreting results. Games on the same day are not leaked into one another's features.

## Soccer historical source

```bash
python ingest_v8.py --source soccer_epl_2324 --output data/epl_2324.csv
python ingest_v8.py --source soccer_epl_2425 --output data/epl_2425.csv
```

**Critical limitation:** Soccer draws are excluded because this v8 classifier predicts binary home/away wins, not the standard three-way soccer market. It is not suitable for soccer 1X2 betting or draw forecasts. Additional historical files must be combined for a multi-season evaluation.

## Use local archived data when internet access is blocked

```bash
python ingest_v8.py --source nflverse --input-csv /path/to/downloaded_games.csv --output data/nfl_full.csv
python backtest_v8.py --input data/nfl_full.csv --output reports/nfl_multiseason
```

Or use `--source normalized` with `date,sport,home_team,away_team,home_score,away_score`, optional `season,neutral_site`. The downloader records source SHA256, row count, and download provenance. Failed downloads never silently replace real games with fabricated results.

## Separate synthetic multi-season integration test

```bash
python make_synthetic_test.py --output data/SYNTHETIC_3seasons.csv
python backtest_v8.py --input data/SYNTHETIC_3seasons.csv --output reports/SYNTHETIC_integration --min-train 40
```

The generated teams and games are **synthetic**. This test verifies that season splitting and reporting execute; its accuracy is not a sports prediction claim.

## Model and methodology

- Pregame Elo and last-five game form features; same-day games update only after all same-day predictions.
- Logistic regression trained on preceding games, with a provisional fixed-weight Elo/logistic blend.
- Per-sport training; date-ordered prequential predictions; season-level accuracy, Brier score, log loss.
- Offline dashboard and research-only market-screening utilities inherited from v7.
- `season_metrics.csv` reports seasons after the first season; these are *rolling-origin* historical evaluations, not a prospective validation study.

## Known limitations

Data coverage is uneven across sports; soccer draws are excluded; no injuries, lineups, actual market prices, fees, closing lines, live Polymarket integration, quantum computing advantage, or verified positive EV. Source datasets may have licensing/attribution requirements. This application is a research tool, not financial advice.

## v9: Run real data in GitHub Actions (solves local network restrictions)

The `run_public_backtests.py` entry point fetches public nflverse NFL and Football-Data EPL archives, records source checksums, combines EPL seasons, runs chronological backtests and saves diagnostic reports. The GitHub Actions workflow `.github/workflows/real-data-backtest.yml` runs on demand and each Monday. It fails if no real multi-season evaluation is produced and uploads its reports even on failure. **The GitHub-hosted execution has not been run or verified by this package's author.**

1. Create a new GitHub repository and upload the *contents* of this folder (including `.github`).
2. Open the repository's **Actions** tab, select **QISO public historical backtests**, and choose **Run workflow**.
3. When the job completes, open the workflow run and download the `qiso-real-backtest-*` artifact. Check `download_status.json` and `backtests/*/season_metrics.csv`.

Or run on any internet-connected computer:

```bash
pip install -r requirements.txt
python run_public_backtests.py --output reports/public --require-success
```

Caveats: soccer draws are excluded, so this is a conditional home-vs-away win research model, **not** a complete 1X2 soccer model. NFL results can include old and recent seasons; inspect the archive's completeness and season definitions. Models have not been proven profitable, and market odds are not used in these backtests. The workflow requires access to public download hosts, which is unavailable in some sandboxes.

### 2026-11-25 maintenance release
Run `python -m pytest -q`, `python historical_audit.py`, and `python daily_qiso.py --as-of 2026-11-25 --sports cbb nba nhl nfl --days 2` from the extracted archive. The NFL audit uses bundled, draw-excluded nflverse history (not independently refreshed), with a chronological holdout and no market comparison. Current/future reports exclude fixtures with elapsed or invalid kickoff timestamps. Cached schedules cannot authorize live quotes. Offline forecasts remain research-only. DNS failures prevented ESPN/Kalshi refresh during this run. See reports/audit for outputs. No demonstrated market edge.

### Forecast ledger audit (2026-11-25)
Run `python forecast_ledger.py --reports reports/ledger_release --history data/live_replay` to evaluate the earliest verified pregame forecast per event against matching final scores. Cached or post-start forecasts are excluded. Reports accuracy, multiclass Brier score, log loss and mean top confidence; no ROI inference. Input reports must be trusted, immutable records; the audit does not independently authenticate timestamps or source data.

### GetDown24/7 manual odds intake (experimental)
Copy `config/getdown247_template.csv` and enter manually observed odds from an authorized account. Use ESPN event IDs, UTC timestamps with offsets, American odds, home/away spread lines relative to the selected team, and over/under totals. Leave moneyline line blank. Run `python daily_qiso.py --as-of 2026-11-25 --history data/espn_cache --sports nfl nba nhl cbb --sportsbook-snapshot your_snapshot.csv`. JSON includes observations separately from executable markets. No live API, matchup verification, no-vig comparison or automatic collection is implemented. Manual rows never trigger research flags. Do not store credentials in the CSV. Test with `python -m pytest -q`.

### 2026-11-26 paired sportsbook benchmarks
The manual snapshot importer now emits `sportsbook_benchmarks` in the daily JSON. Exact simultaneous opposite sides are normalized by their summed implied probabilities (proportional no-vig approximation). Spread lines must be complementary; totals must match. Integer lines and NFL moneylines are excluded because push/tie settlement is not verified. These are unverified manual benchmarks, never executable quotes or research flags. Run `python -m pytest -q` and `python daily_qiso.py --as-of 2026-11-26 --history data/espn_cache --sports cbb nba nhl nfl --days 1 --output reports/benchmark_release`. No actual sportsbook snapshot was supplied for this run.

## 2026-11-26 pregame release

Parent archive: `QISO_Upgraded_2026-11-26_closing.zip` (SHA-256
`62b2f32be20ecb9f52a816130449f5a148bf9ecfa09f7f443bbc1fa6743356bd`).
Current and future fixture filtering requires an explicit timezone and accepts
mixed ISO 8601 offsets. The scheduled job verifies online fixtures before using
reviewed contract mappings. If refresh fails or online reporting exits with a failure,
it generates a cached report without contract mappings. Forecast and settlement
audits live in a child directory so their JSON outputs are outside the input scan.

From the extracted archive, install `requirements.txt` in a Python 3.11 or 3.12
environment. Run the commands below during the Pacific date being tested to exercise
the current pregame cutoff. Historical dates exercise replay mode instead.

```bash
python -m pytest -q
python historical_audit.py
day="$(TZ=America/Los_Angeles date +%F)"
python daily_qiso.py --as-of "$day" --sports cbb nba nhl nfl --days 1 --output reports/check
python daily_qiso.py --as-of "$day" --sports cbb nba nhl nfl --days 1 --online-fixtures --output reports/check/online
mkdir -p reports/check/audits
python forecast_ledger.py --history data/qiso_history --reports reports/check/online > reports/check/audits/forecasts.json
python settle_qiso.py --history data/qiso_history --reports reports/check/online --as-of "$day" > reports/check/audits/settlement.json
```

For a live quote run, add `--contracts config/contracts.json` to the online
command after reviewing each mapping and its fees against the exact contract.
For recovery after a source outage, keep the last successful reports, rerun with
`--history data/espn_cache` without online options, then rerun the workflow
after connectivity returns. Use GitHub Actions **Run workflow** to exercise
the hosted job and inspect the per-league artifacts and feed errors.

This release passed 42 local tests and four shell workflow branch checks with stubbed
commands. GitHub-hosted execution remains unverified. The live ESPN run returned 21
pregame NCAAB forecasts and 3 NFL forecasts. It returned zero NBA and NHL forecasts
for the requested Pacific date. The bundled draw-excluded NFL audit evaluated 1,856
holdouts with model log loss 0.6660 versus 0.6928 for training outcome frequencies.
Daily cache holdouts were 350 NCAAB, 78 NBA, 101 NHL and 68 NFL. No contract mapping
was supplied for the live run. Executable prices, fees, market-relative performance,
settlements and return remain unverified. Reports are under
`reports/pregame_release`.

### Experimental live module (2026-11-26)
`qiso.live.live_rows` extracts in-progress ESPN score, period, clock and canonical source IDs; the observation timestamp is not a verified provider timestamp. `qiso.live.estimate` accepts a pregame binary home-win probability and historical margin standard deviation, then scales the remaining margin mean and variance by regulation time. It is an experimental approximation, not a calibrated live model; ties, overtime, possession and lineup effects are excluded. It rejects invalid clocks and overtime and never flags a research candidate. Run `python -m pytest -q` to reproduce tests. Historical timestamped live snapshots and held-out calibration are required before dashboard or market integration.

### Residual calibration experiment (2026-11-26)
Run `python residual_calibration.py reports/residual_calibration/residuals.csv` and `python -m pytest -q`. A date-separated 920/936 split showed worse Brier and log loss after logistic recalibration; do not promote this correction. Transform audit is exploratory and permutation exchangeability is unverified. No market edge established.

# QISO — operations guide

_Last updated 2026-11-28 ~6:55 AM PT (live feeds added). Research / paper-forecast system only: it places no bets, posts nothing, and publishes nothing._

## What it is

QISO forecasts team-sport games (NFL, NBA, college football, men's college basketball, NHL, EPL soccer). Each day it:

1. **Ingests** public ESPN scoreboards (results + upcoming fixtures, ~430 days of history) into `data/espn_cache/` — no API key needed.
2. **Forecasts** each upcoming game with the QISO v11 score model (Elo + last-5 form + rest → ridge regression score projection → win/draw/loss probabilities, projected spread, projected total, 80% intervals) and validates it on a chronological holdout. → `reports/daily/<as_of>_<utc>.json/.html`
3. **Records** paper forecasts for the *frozen* challenger candidates (v0.9 protocol in `challenger/results/prospective_freeze.json`) in a local SQLite **prospective ledger**, with the QISO probability stored as the paired baseline. → `data/ledger/prospective.db`
4. **Settles** finished games from freshly captured ESPN final scoreboards (raw JSON + SHA-256 kept in `data/ledger/snapshots/`).
5. **Audits**: forecast-vs-result ledger, contract settlement simulation, historical NFL holdout, paired candidate-vs-baseline prospective audit. → `reports/daily/audits/`
6. **Exports** a readable picks CSV, plus rows shaped like your Notion **QISO Runs** data source, with read-only Kalshi YES asks as a market reference. → `reports/daily/picks/`
7. **Dashboards**: static snapshot `reports/public/index.html`, and the read-only web service (`web_service.py`): `/` status dashboard, `/daily` newest forecast report, `/api/status`, `/healthz`.

## Run it

```bash
cd /workspace/uploaded-system
./run_daily.sh                 # full run, (re)starts web service on port 8742
./run_daily.sh --no-serve      # same, without the web service
./run_daily.sh --offline       # cached data only (forecasts not pregame-verified, not ledgered)
SPORTS="nfl nba cfb" DAYS=2 PORT=8742 ./run_daily.sh
```

A full run takes about 45 seconds once the cache exists (the first cache bootstrap takes about 1–2 minutes per sport). Logs go to `logs/run_daily-<date>.log`, and the exit code is non-zero if any step failed. Run it once a day in the morning Pacific. Re-running is safe: the ledger keeps the *first* pregame forecast per event, and settlement is idempotent. Run it again after the evening games to settle them sooner.

**Win-Loss record (/record), NB-42:** right after settlement, `run_daily.sh` rebuilds the Win-Loss record from the graded prospective ledger:

```
.venv/bin/python -m qiso.record_rebuild          # writes data/record_ledger.json, prints ledger / CLV-summary / picks-log records
.venv/bin/python -m qiso.record_rebuild --check  # exit 1 if data/record_ledger.json is behind the ledger
```

/record rebuilds from `data/ledger/prospective.db` when the page is requested, so it stays current as long as the settled ledger is committed and deployed. `data/record_ledger.json` is the committed snapshot, and `data/graded_picks_log_record.csv` is a copy of the separate hand-graded picks log (`/workspace/predictions/record.csv`) that /record shows as a labeled comparison. Before this change, /record read `data/clv_summary.json`, a closing-line file built once on Dec 19 (Nov 28 - Dec 18), which is why the page stopped at Dec 18.

**Scheduling:** this box has no cron. Use one of these:
- the bot's daily routine, which runs `/workspace/uploaded-system/run_daily.sh` and reads `reports/daily/picks/picks-<date>.csv`;
- `.github/workflows/qiso-daily.yml` after uploading to a GitHub repo (not done; nothing was pushed);
- cron or systemd on any always-on machine: `35 8 * * * /path/run_daily.sh --no-serve`.

**Web service:** `PORT=8742 QISO_LEDGER_PATH=$PWD/data/ledger/prospective.db .venv/bin/python web_service.py` (PID in `logs/web_service.pid`). Ports 8000 and 8010 are taken by other services on this box.

**Tests:** `.venv/bin/python -m pytest -q` (112 tests).

## Live data (added 2026-11-28)

All feeds are free and public, with **no keys required**. Each pull is saved as a gzip raw envelope with its URL, pull time and SHA-256 under `data/live/raw/`. An unchanged payload is not saved twice. Scoreboards are kept 1 day and injuries 7 days.

| Feed | Source | Leagues | Output |
|---|---|---|---|
| Sportsbook lines: moneyline, spread, total (current + open) | ESPN scoreboard `competitions[].odds`. The book is DraftKings when ESPN shows it. | NFL, NBA, CFB, NCAAB, NHL, EPL (EPL includes the draw price) | `data/live/odds_history.csv` → `config/sportsbook_snapshot.csv` (first + latest per line, read by `daily_qiso.py` as provider `espn:<book>`) and `data/live/market_latest.csv` |
| Game status and live scores | ESPN scoreboard | all 6 | `data/live/live_status.json`, `/api/live`, live board at `/daily` |
| Injuries | ESPN league injury reports (`.../{league}/injuries`) | NFL, NBA, NHL, CFB. ESPN's CFB feed is nearly empty and stale. ESPN publishes none for NCAAB or EPL. | `data/live/injuries/<sport>.csv` |
| Kalshi prices | public market data, `api.elections.kalshi.com` | NFL, NBA, CFB, NHL game winners | `reports/daily/picks/kalshi_asks-<date>.csv` |
| The Odds API (optional) | `THE_ODDS_API_KEY` env var (free tier available) | all 6 | extra `oddsapi:<book>` rows. Skipped and reported when the key is unset. |

**Picks CSV additions:**
- `market_total`, `model_total`, `total_diff`, `ou_p_over`, `over_under_pick`
- `market_home_spread`, `model_home_spread`, `ats_lean`
- `market_ml_home/away`, `market_novig_pick`, `model_minus_novig`
- `injury_flags`, `key_player_out`
- `game_state`, `game_detail`, `live_score`

**How the over/under call works:** the call is Over or Under depending on the sign of model total minus market total. It is "clear" when the gap is at least NFL 3, CFB 4, NBA/NCAAB 5, NHL 0.5 or EPL 0.4 points; otherwise it is "lean". `ou_p_over` is a normal approximation: it uses the v2 residual SD where v2 is active and the v1 80% total interval otherwise. `ou_tier` (A/B/C) is described under *Totals model v2*.

**Totals:** see *Totals model v2* below. Each league uses whichever totals model won its out-of-sample test.

**Injury flags:** win probabilities are never adjusted. Totals get the small documented adjustment described under *Totals model v2* (QB out: −2.5; NBA star out: −2.0). All flags are listed. The flags show:
- **KEY** players: NFL and CFB quarterbacks, and NHL goalies, that are out, on IR, doubtful or questionable;
- the names of NBA players who are out;
- per-team counts of out players for the other leagues.

Only entries updated in the last 30 days count. `key_player_out` is true when a key player is out.

### Live mode

```bash
./run_live.sh --once                                   # one refresh cycle
nohup ./run_live.sh > logs/run_live.nohup 2>&1 &       # loop until UNTIL (default 23:59 PT)
INTERVAL=5 IDLE=30 UNTIL=22:30 SPORTS="nfl nba cfb" ./run_live.sh
kill "$(cat logs/run_live.pid)"                        # stop
```

Each cycle does the following:
1. If today has no report yet, it runs `run_daily.sh --no-serve` first.
2. It re-pulls ESPN odds, scores and injuries, and refreshes the Kalshi asks.
3. It settles finished games in the prospective ledger. It only captures a scoreboard once ESPN marks one of the pending games final.
4. It re-exports the picks and live board, and runs `ensure_web.sh`. That script restarts the port-8742 service if it is down or older than `web_service.py`, and never touches other ports.

The loop polls every `INTERVAL` minutes while a game is live or starts within 3 hours, and every `IDLE` minutes otherwise. Logs go to `logs/run_live-<date>.log`.

**Web routes:**
- `/daily`: live board, auto-refreshes every 60 s
- `/daily/report`: full model report
- `/api/live`: feed status plus game states
- `/`, `/api/status`, `/healthz`

## Totals model v2 (added 2026-11-28)

Version string: `QISO totals v2 (off/def ratings + rest + injury adj) 2026-11-28`. The old totals (from the v1 ridge score model) are kept: they're still computed, exported as `model_total_v1`, and used wherever v2 did not win.

**How v2 works** (`qiso/totals_model.py`):
- **Team ratings.** Each team gets an offence and a defence rating, updated after every game from opponent-adjusted errors: home points = league mean + HFA/2 + home offence + away defence.
  - The update step (eta) gives recency weighting.
  - Shrinkage toward 0 (lam) applies after each game.
  - Ratings are pulled back 40% when a team has been idle for more than 45 days (off-season).
  - League mean and home advantage update slowly.
- **Rest.** A small adjustment for back-to-back and 2-day rest, fitted on training residuals with ridge regression.
- **Pace.** No pace model: ESPN's free data has no possessions or plays. Pace is captured implicitly, because a fast team shows up as high offence plus weak (high) defence.
- **Injuries.** Simple and documented, applied live only, and **not** part of the validation because historical injury reports aren't available:
  - NFL/CFB: −2.5 points to a team whose QB is listed Out or Doubtful (not IR; one per team).
  - NBA: −2.0 points for each top-40 scorer by PPG (from ESPN stats) listed Out, capped at 2 per team.
  - The adjustment is applied to whichever totals model is active. It shows in `injury_total_adj` and `injury_adj_reasons`.
- **P(over).** Normal distribution with the training residual SD.
- **Tiers.** By |P(over) − 0.5|: A ≥ 0.12, B ≥ 0.06, otherwise C. Tiers measure model-vs-market **disagreement**, not proven edge. Each pick carries its tier's backtest hit rate (`ou_tier_backtest_hit`).

**Validation** (`validate_totals.py` → `reports/daily/audits/totals_validation.json`, `data/models/totals_v2.json`):
- Test set = the last 25% of games (same split as the score model). Parameters are chosen on the training period only.
- v1 is evaluated walk-forward, refit before each test date.
- Market totals = ESPN pickcenter closing totals (DraftKings/ESPN BET), from `fetch_market_history.py` → `data/market_history/<sport>.csv`.
- Rule: switch to v2 only if its MAE is lower **and** its O/U hit rate against the market is at least v1's.

Results from the 2026-11-28 run:

| Sport | Test games | MAE v1 / v2 / market | Prediction SD v1 / v2 / market | Corr. with actual v1 / v2 | O/U hit vs market v1 / v2 | Decision |
|---|---|---|---|---|---|---|
| NFL | 119 | 11.32 / 11.10 / 10.34 | 1.8 / 3.1 / 5.0 | −0.09 / 0.25 | 49.6% / 47.1% | keep v1 |
| NBA | 435 | 16.30 / 15.03 / 14.21 | 3.3 / 6.7 / 8.2 | 0.14 / 0.26 | 50.9% / 49.5% | keep v1 |
| CFB | 734 | 14.50 / 13.37 / 12.89 | 2.4 / 5.2 / 6.9 | 0.02 / 0.36 | 47.1% / 49.1% | **v2** |
| CBB | 1,996 | 15.40 / 14.14 / 12.96 | 2.9 / 7.9 / 9.4 | 0.03 / 0.38 | 51.3% / 50.8% | keep v1 |
| NHL | 486 | 1.843 / 1.842 / 1.837 | 0.15 / 0.38 / 0.46 | 0.03 / 0.09 | 48.9% / 48.9% | v2 (effectively a tie) |
| Soccer | 110 | 1.46 / 1.41 / 1.42 | 0.19 / 0.07 / 0.43 | −0.17 / −0.01 | 47.3% / 50.0% | v2 (small sample; nearly flat) |

**What this means:**
- v2 is a clearly better *totals predictor* than v1 everywhere except soccer: lower MAE, realistic spread, and positive correlation with actual totals.
- **Neither model beats the market total.** Market MAE is lower in every sport, and no O/U hit rate is reliably above 50%.
- In NFL, NBA and CFB, v2's tier-A calls (biggest disagreement with the market) hit only 40–43% out of sample. When the model strongly disagrees with the market, the market is usually right.
- Treat O/U calls as informational.

**Re-running:** `run_daily.sh` re-fetches market history and re-validates when `data/models/totals_v2.json` is more than 6 days old. Every daily and live cycle runs `totals_forecast.py` → `data/live/totals_v2.csv` before `export_picks.py`. Manual commands:
```bash
.venv/bin/python fetch_market_history.py --sports nfl nba cfb cbb nhl soccer --since 2026-03-01
.venv/bin/python validate_totals.py --sports nfl nba cfb cbb nhl soccer
.venv/bin/python totals_forecast.py && .venv/bin/python export_picks.py
```

## Notion logging (optional export_to_notion step)

The scripts **cannot** write to Notion: there is no Notion API key, and the code makes no outbound writes. Logging to the **QISO Runs** data source goes through the bot's Notion connector, using rows shaped by `export_picks.py` (`reports/daily/picks/notion_qiso_runs-<date>.csv`).
- Each logging pass uses one `Run ID`.
- Before creating rows, check for existing rows with that Run ID so nothing is duplicated.
- Existing rows are never modified or deleted.
- The first logged run, `qiso-totals-v2-20261128-0828PT`, covers NFL, NBA and CFB games with market lines for Nov 28–29.

## Key outputs

| What | Path |
|---|---|
| Daily forecast report (HTML/JSON) | `reports/daily/<date>_<utc>.html` / `.json` (newest is served at `/daily`) |
| Picks (winner, prob, projected spread/total, Kalshi ask, model−market) | `reports/daily/picks/picks-<date>.csv` |
| Notion QISO Runs rows | `reports/daily/picks/notion_qiso_runs-<date>.csv` |
| Kalshi asks / proposed contract mappings | `reports/daily/picks/kalshi_asks-<date>.csv`, `config/contracts.proposed.json` |
| Prospective ledger (SQLite) + backups | `data/ledger/prospective.db`, `data/ledger/backups/` |
| Audits | `reports/daily/audits/*.json` |
| Static dashboard | `reports/public/index.html` |
| Run logs | `logs/` |

## Secrets and inputs

**No API keys are required** for the core pipeline. ESPN scoreboards and Kalshi public market data are unauthenticated reads. Optional inputs that are **missing today**:

| Input | Purpose | Status |
|---|---|---|
| `config/contracts.json` (reviewed contract mappings with verified fees) | Live quote screen in `daily_qiso.py`, research flags, `settle_qiso.py` contract simulation | **Missing.** `config/contracts.proposed.json` is auto-generated with `reviewed:false`. A person must check each mapping and fee, set `reviewed:true`, and copy it into `contracts.json`. The safeguard in `qiso/quotes.py` refuses unreviewed contracts. |
| `config/sportsbook_snapshot.csv` | Sportsbook benchmarks and over/under calls | **Now auto-generated** from ESPN odds on every run. Manual getdown247 rows are still supported. |
| `THE_ODDS_API_KEY` | Optional second odds source | Not set, so it is skipped. ESPN covers all 6 leagues. |
| `QMI_LEDGER_PATH` (market SQLite) | Market ledger panel on the dashboard | Not configured. Shows `not_configured`. |
| Notion API / Notion connector | Writing rows to QISO Runs | No sync from the script. The CSV is ready for the bot's Notion connector or a manual import. |
| GitHub / Render credentials | Public hosting (`render.yaml`, `deployment_bundle.py`) | Not used. Nothing was published. |

## What was fixed or built (2026-11-28)

- **Bug (ingest crash):** `qiso/feeds.py` crashed on an empty ESPN event stub (CFB 2025-10-18, `KeyError: 'competitions'`). It now skips malformed events.
- **Bug (NBA blocked):** All-Star/Pro Bowl exhibition games use placeholder teams and produced duplicate matchups. That made NBA "unavailable" in every report. They are now filtered (`ALLSTAR` competition type), and the cached dates were re-fetched.
- **Bug (Kalshi blocked):** `external-api.kalshi.com` returns 403 `ip_blocked`. The default is now Kalshi's public host `api.elections.kalshi.com` (override with `QISO_KALSHI_MARKETS_URL`).
- **Missing link (new `prospective_recorder.py`):** the frozen prospective ledger had never received a real forecast. This script computes the frozen challenger candidates for real fixtures from ESPN history and records them. It imports the frozen code and does not modify it; the manifest hashes are verified on every run.
- **Missing link (new `settle_prospective.py`):** captures ESPN final scoreboards for pending games and settles them through the existing snapshot and settlement bridge.
- **New `propose_kalshi_contracts.py`:** proposes read-only Kalshi game-winner mappings and records asks.
- **New `export_picks.py`:** picks CSV and Notion-shaped rows.
- **`web_service.py`:** added the `/daily` route and a link from the dashboard.
- **New `run_daily.sh`:** single entrypoint with per-step failure reporting and an automatic offline fallback.
- **Tests:** added `tests/test_operational_bridge.py` and a `/daily` test. All new test data is **synthetic** and labelled as such.

## Current status (first operational run, 2026-11-28 ~05:50 PT)

- Tests: 100/100 passed at baseline; 104/104 pass now (4 new).
- Real ESPN data was refreshed for all 6 sports. All 6 validated, and 237 pregame forecasts were produced for Nov 28–29: NFL 10, NBA 15, CFB 62, NCAAB 126, NHL 15, EPL 9.
- Holdout vs. frequency baseline (log loss): NFL 0.651 vs 0.738; NBA 0.673 vs 0.693; CFB 0.605 vs 0.694; NCAAB 0.523 vs 0.590; NHL 0.682 vs 0.692; EPL 1.088 vs 1.076 (worse than baseline).
- The prospective ledger holds 237 pending paper forecasts. **None are settled yet** because no game had finished at run time. The next run after the games finish settles them. The paired audit reports `insufficient_data` until there are 1,000 forecasts per sport, by design.
- Kalshi asks matched 72 of 102 NFL/NBA/CFB/NHL fixtures.

### Live-feed status (2026-11-28 6:50 AM PT run)

- **Market lines** (moneyline/spread/total), by games with lines out of games forecast: NFL 10/10, CFB 62/62, NBA 5/15 (Sunday lines not posted yet), NCAAB 60–63/126, NHL 13/15, EPL 9/9.
- **Injury flags:** NFL 10/10 games, NBA 15/15, NHL 15/15. CFB, NCAAB and EPL have none, because ESPN publishes no usable feed for them.
- **Kalshi asks:** NFL 10, NBA 14, NHL 15, CFB 33.
- **Live mode** is running in the background until 23:59 PT (`logs/run_live.pid`). The web service is on 8742.

## Known limitations (inherited, still true)

- The model inputs are scores, Elo, form and rest only. There are **no injuries, quarterbacks, lineups or weather**. The NFL model trains on about 1.5 seasons of ESPN history. Some picks differ from the market by 20–30 points (for example ATL @ MIN and NE @ LAC on Nov 29). Treat those as model blind spots, not edges.
- No market edge has been demonstrated. Research flags stay off unless advanced inputs are verified.
- Timestamps in the ledger are asserted locally, not externally authenticated.
- `live_feed: not_connected` on the dashboard refers to in-game live data, which is still experimental.

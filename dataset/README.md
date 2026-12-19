# QISO track record — research dataset

This file explains `qiso_track_record.csv`: the settled track record of **QISO**, a sports
forecasting system. Every row is one pick on one game that has already been played and graded.
The file is meant for people studying how accurate forecasts are, including AI-assisted
predictions.

- **Rows:** 1,722 settled picks (plus one header line)
- **Game dates:** 2026-11-28 to 2026-12-18 (Pacific dates)
- **Sports:** college basketball (CBB), college football (CFB), NBA, NFL, NHL, soccer
- **Built by:** `export_research_dataset.py` in the repository root (read-only on all sources)

## What each column means

| Column | Plain-English meaning |
|---|---|
| `record_id` | A unique, stable ID for the row. It starts with `PL-` (prospective ledger), `DP-` (daily picks CSV) or `NR-` (Notion QISO Runs). |
| `pregame_timestamp` | When the pick was made or recorded, in UTC (ends in `Z`). It is always before the game started. See "Timestamps" below for how trustworthy each source's time is. |
| `game_date` | The day the game was played, `YYYY-MM-DD`, in Pacific time. |
| `sport` | `NFL`, `NBA`, `CFB` (college football), `CBB` (college basketball), `NHL`, or `SOCCER`. |
| `game` | The matchup, written `Away Team @ Home Team`. One neutral-site bowl game is written `Team vs Team (neutral site)`; there the score follows the listed order. |
| `pick_type` | `winner` (who wins the game) or `total` (over/under on the combined score). There are no spread picks in this dataset. |
| `pick` | The predicted outcome, e.g. `Green Bay Packers win`, `Under 55.5`. |
| `confidence_label` | `High`, `Medium`, or `Low` when the pick was given a confidence label (daily picks only). Blank means unrated. |
| `tier_abc` | The A/B/C totals tier recorded by QISO (Notion totals only). A is the strongest tier. Blank means no tier was assigned. |
| `model_projection` | For winner picks: the model's win probability for the picked side (0 to 1). For Notion totals: the model's projected combined score. Blank when no model number was recorded (daily picks). |
| `market_line` | The market at pick time. For ledger and Notion winner picks: the market's probability for the picked side (0 to 1; ledger = sportsbook no-vig baseline, Notion = the no-vig or Kalshi price noted on the row). For totals: the over/under line. For daily winner picks: the point spread as recorded, e.g. `spread OKC -4.5`. |
| `final_score` | The final score as `away score`-`home score` (listed order for the neutral-site game). |
| `result` | `win`, `loss`, or `push` (a push is a tie with the line). No pushes occurred in this export. |
| `source` | Where the row came from: `prospective_ledger`, `daily_picks_csv`, or `notion_qiso_runs`. |
| `model_version` | The model that made the pick, when recorded. Blank for daily picks, which were AI-assisted picks made from lines, injuries and news rather than one named model. |

## Where the data comes from

1. **`prospective_ledger` — 1,334 rows.** Every settled forecast in `data/ledger/prospective.db`
   (tables `forecasts` and `settlements`). The ledger stores only winner forecasts: outcome
   0 = home win, 1 = draw, 2 = away win. The pick is the outcome with the highest model
   probability. Team names and final scores come from the saved ESPN scoreboard snapshots in
   `data/ledger/snapshots/`; every saved score agrees with the ledger's recorded outcome.
   The ledger stores a model-version fingerprint (SHA-256); it is the frozen "candidate" model.
2. **`daily_picks_csv` — 310 rows.** The daily picks files `picks-*.csv` (Nov 28 – Dec 18, 2026),
   which hold one winner pick and one over/under pick per game, each with a High/Med/Low label.
   155 settled games give 310 rows. The 8 games on Dec 19 were not finished/graded yet and are
   left out. Every recorded result was re-checked against the final score, and scores were
   checked against ESPN snapshots where a snapshot exists.
3. **`notion_qiso_runs` — 78 rows.** The Notion database "QISO Runs" (read on Dec 19, 2026).
   A snapshot of its pick rows is saved in `dataset/sources/notion_qiso_runs.json`.
   Notion has no result column, so each pick was graded from the ESPN final score.

## Deduplication rules

- **Notion daily pages.** 15 rows in QISO Runs are daily pages ("Predictions — Dec 18, 2026", etc.).
  They hold the same picks as the daily picks CSVs (same games, same counts every day), so they
  are **not** added again; the CSV version is kept with `source = daily_picks_csv`.
- **Notion winner picks.** 86 of the 87 Notion winner picks are for games already settled in the
  prospective ledger, so they are left out. The one kept Notion winner pick is
  South Carolina @ Clemson (Nov 28): the ledger never settled that game because its kickoff time
  changed (ledger 20:00 UTC vs ESPN 20:10 UTC), but the game was played (Clemson won 21-17).
- **Notion totals picks.** All 77 were kept, because the ledger stores only winner picks.
- **Different sources can cover the same game.** The ledger, the daily picks and the Notion totals
  are separate prediction processes. The same game and pick type shows up in both the daily picks
  and the ledger for 139 winner picks, and in both the daily picks and Notion for 35 totals.
  These are kept as separate rows because they are separate picks (sometimes on opposite sides),
  and `source` tells them apart. **If you want one row per game, filter on `source` first.**
- Local files named `reports/daily/picks/notion_qiso_runs-*.csv` are exports of the daily model
  slate (winner forecasts only), not the live Notion database, and were not used as a source.

## Timestamps

- **Ledger:** `pregame_timestamp` is the ledger's `generated` time. The ledger only accepts
  forecasts made before kickoff, and all 1,334 rows were checked: generated time < start time.
  These are the strongest timestamps in the dataset.
- **Notion:** `pregame_timestamp` is the Notion "Run Time" (Nov 28, 2026, 16:27 UTC). All rows
  were checked to be before kickoff.
- **Daily picks:** there is no stored pick timestamp. The time used is the time the betting lines
  were pulled that morning, as written on each day's Notion page or line-source note (for example
  "pulled 9:03 AM PT"). This is a **locally asserted** time, not a ledger-verified one. All 155
  games were checked: the line-pull time is before kickoff. Treat these timestamps as
  approximate (the picks were written around that time).

## Coverage gaps

- Ledger: winner picks only; no totals or spreads. One forecast (South Carolina @ Clemson) was
  never settled by the ledger because of the kickoff-time change.
- Daily picks: NFL, NBA and CFB only; no model probability was recorded, so `model_projection` is blank.
- Notion: one run on Nov 28, 2026 (NFL, NBA, CFB); no High/Med/Low labels.
- Confidence labels exist only for daily picks; A/B/C tiers exist only for Notion totals.

## Summary statistics

Total settled rows: **1,722**.

**By source**

| Source | Rows | Win-Loss | Win % |
|---|---|---|---|
| prospective_ledger | 1,334 | 958-376 | 71.8% |
| daily_picks_csv | 310 | 170-140 | 54.8% |
| notion_qiso_runs | 78 | 42-36 | 53.8% |

**By sport**

| Sport | Rows | Win-Loss | Win % |
|---|---|---|---|
| CBB | 906 | 690-216 | 76.2% |
| CFB | 206 | 128-78 | 62.1% |
| NBA | 300 | 171-129 | 57.0% |
| NFL | 129 | 82-47 | 63.6% |
| NHL | 143 | 84-59 | 58.7% |
| SOCCER | 38 | 15-23 | 39.5% |

**By pick type**

| Pick type | Rows | Win-Loss | Win % |
|---|---|---|---|
| winner | 1,490 | 1,058-432 | 71.0% |
| total | 232 | 112-120 | 48.3% |

**Daily picks by confidence label**

| Confidence | Win-Loss | Win % |
|---|---|---|
| High | 30-4 | 88.2% |
| Medium | 50-32 | 61.0% |
| Low | 90-104 | 46.4% |

**Overall: 1,170-552 (67.9%).** This overall number mixes very different sources. Most rows are
ledger college-basketball winner picks, which include many lopsided games against small schools,
so the overall rate looks higher than the harder daily picks (54.8%). Compare within a source,
sport and pick type, and against the market line, rather than using the overall rate.

## Privacy

The dataset leaves out bankroll settings, dollar amounts and stakes, pick reasons and personal
notes, names, emails, and links to private Notion pages. Parlay/combo pages in Notion were not
included because they contain stake amounts.

## Disclaimer

This dataset is for research on forecasting accuracy and AI-assisted prediction only.
It is **not betting advice**.

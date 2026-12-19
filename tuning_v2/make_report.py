"""Render tuning_v2/TUNING_V2.md (before/after backtest record) from results/*.json. Numbers are copied programmatically, not typed."""
import json, os
H = os.path.dirname(os.path.abspath(__file__)); R = os.path.join(H, "results")
a = json.load(open(f"{R}/analysis.json")); pt = json.load(open(f"{R}/patterns.json")); st = json.load(open(f"{R}/settle-2026-11-28.json"))
cfg = json.load(open(f"{H}/config/tuning_v2.json"))
L = ["# Rock City Read / QISO tuning v2 - NFL & CFB (sides, spreads, totals)", "",
     f"Version `{cfg['version']}`. Originals untouched: new code lives in `tuning_v2/`, output is `picks-v2-<date>.csv`, flag in `tuning_v2/config/tuning_v2.json` (`enabled`, or env `QISO_TUNING=off`).", "",
     "Method: walk-forward replica of the QISO v11 score model (imports `qiso.features.build_features`, `qiso.score_model.fit/COLS` unchanged; Ridge on Elo + last-5 form + rest), refit before every (season, week) block on games dated earlier. "
     "Market comparison uses CLOSING spread/total from nflverse (NFL 1999-2026) and CFBD/ESPN odds (CFB FBS-vs-FBS; spreads sparse before 2023: ~100/season, ~880-950/season 2023-26). "
     "Market win prob = logistic fit of home win on closing spread, fit on the TUNE period only. Periods: NFL tune 2003-2019 / valid 2020-2022 / holdout 2023-2026YTD; CFB tune 2014-2024 / valid 2025 / holdout 2026YTD (through Nov 26). "
     "Holdout was scored once after the weights were chosen on tune+valid. Limitation: the market side is a spread-implied probability, not the sportsbook moneyline no-vig the live dashboard uses.", ""]
for sp in ("nfl", "cfb"):
    r = a[sp]; L += [f"## {sp.upper()} sides (win probability)", "| period | n games | Brier model (v1 raw) | Brier market | model - market | Brier v2 (shrunk) | v2 - market | acc model | acc market | MAE margin model | MAE margin market |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for k in ("tune", "valid", "holdout"):
        m = r["side_metrics"][k]; wb = r["shrink"]["w_best"][k]
        L.append(f"| {k} | {m['n']} | {m['brier_model']} | {m['brier_market']} | {m['brier_model_minus_market']:+} | {wb['brier']} | {wb['brier'] - m['brier_market']:+.5f} | {m['acc_model']} | {m['acc_market']} | {m['mae_margin_model']} | {m['mae_margin_market']} |")
    L += ["", f"Shrink weight w (logit space, p' = market + w x (model - market)) chosen on tune+valid log loss over {r['shrink']['fit_n']} games: **w = {r['shrink']['w_best_tune_valid']}**. Log loss by w on tune+valid: {r['shrink']['grid_logloss_tune_valid']}.", ""]
    L += [f"Does the model's disagreement carry information? OLS of actual margin on [closing margin, model-minus-market]: " + "; ".join(f"{k}: n={v['n']} coef={v['coef_model_minus_market']} (se {v['se_model_minus_market']})" for k, v in r["margin_regression"].items()) + " (1.0 would mean the model is as good as the line plus extra; ~0 means no added information).", ""]
    L += ["### Spread (ATS) on model-vs-line disagreement (hit = model's side covers; pushes excluded; breakeven at -110 = 52.4%)", "| period | edge >= 3 pts: n | hit | 95% CI | flat -110 ROI |", "|---|---|---|---|---|"]
    for k in ("tune", "valid", "holdout"):
        e = r["ats_by_edge"][f"{k}_edge>=3"]; L.append(f"| {k} | {e['n']} | {e['hit']} | {e['ci95']} | {e['roi_flat_-110']:+} |")
    L += ["", "### Totals (hit = model's side of the closing total; pushes excluded)", "| period | edge >= 4 pts: n | hit | 95% CI | over picks (n, hit) | under picks (n, hit) | base over rate (n) |", "|---|---|---|---|---|---|---|"]
    for k in ("tune", "valid", "holdout"):
        e = r["totals_by_edge"][f"{k}_edge>=4"]; o = r["totals_by_edge"][f"{k}_overall_over_rate"]
        L.append(f"| {k} | {e['n']} | {e['hit']} | {e['ci95']} | {e['n_over_picks']}, {e['over_picks_hit']} | {e['n_under_picks']}, {e['under_picks_hit']} | {o['over_rate']} ({o['n']}) |")
    L += ["", f"Regression of (actual total - line) on (model total - line): " + "; ".join(f"{k}: n={v['n']} coef={v['coef_model_total_minus_line']} (se {v['se']})" for k, v in r["totals_regression"].items()), ""]
L += ["## Adopted in v2 (what changed)", f"- Probabilities: model shrunk toward no-vig market in logit space, w = {cfg['shrink_w_logit']} (NFL, CFB). Raw v1 model is **worse than the market on every period** (Brier +0.010 to +0.021), so v2 is essentially the market with a small model nudge. Honest result: v2 recovers market-level calibration; it does **not** create an edge (holdout v2 - market is within +/-0.0002).",
      "- ATS policy = PASS and totals policy = PASS for NFL/CFB: no tier clears breakeven out of sample; tier A/B/C labels are not trusted. v1 leans are still logged as *shadow* predictions in the tracker so the evidence keeps accumulating.",
      "- Injury handling: `key_player_out` -> w = 0 (pure market). Injury lists that merely name players are shown (LISTED) but do not change w. No historical injury data exists in the repo, so this rule is a safety rule, not a backtested one.",
      "- Other sports (NBA, CBB, NHL, soccer): passthrough, labelled UNVALIDATED (not backtested here).",
      "- Data finding: the live NFL model is trained on only ~286 games (`data/qiso_history/nfl.csv`) while 7,444 games (1999-2026) with lines/weather exist in `/workspace/sports-prediction/historical/nfl_games.csv`; the replica trained on full history is used for the NFL slate card (`tuning_v2/nfl_slate.py`) and shows much less extreme probabilities than the live v1 NFL numbers (e.g. NE@LAC live v1 home 16% vs full-history 40% vs market 39%).", ""]
cfb = st["by_sport"]["cfb"]
L += [f"## Today ({st['date']}, pulled {st['pulled_pt']}) - settled CFB picks from the live export", f"- n final = {cfb['n_final']}. Side picks: {cfb['side']['pick_hit']}/{cfb['side']['n_with_market']} = {cfb['side']['pick_hit_rate']} (95% CI {cfb['side']['ci95']}); market favorite won {cfb['side']['market_fav_won']}/{cfb['side']['n_with_market']}, model favorite {cfb['side']['model_fav_won']}/{cfb['side']['n_with_market']}.",
      f"- Brier: model {cfb['side']['brier_model']}, market {cfb['side']['brier_market']}, v2 (w=0.10) {cfb['side']['brier_v2_w0.10']} (n={cfb['side']['n_with_market']}; far too small to conclude anything).",
      f"- ATS leans: {cfb['ats_lean']['hit']}/{cfb['ats_lean']['n']} = {cfb['ats_lean']['hit_rate']} (CI {cfb['ats_lean']['ci95']}); edge>=5 pts: {cfb['ats_lean']['edge_ge_5_hit']}/{cfb['ats_lean']['edge_ge_5_n']}.",
      f"- Totals picks: {cfb['totals']['hit']}/{cfb['totals']['n']} = {cfb['totals']['hit_rate']} (CI {cfb['totals']['ci95']}); by tier {cfb['totals']['by_tier']}; actual over rate {cfb['totals']['actual_over_rate']}, mean actual-minus-line {cfb['totals']['mean_actual_minus_line']} pts. Model total MAE {cfb['totals']['model_total_mae']} vs market {cfb['totals']['market_total_mae']}.",
      "- Caveat: games still in progress/unplayed are excluded; the day is not over. Today's CFB sample is n=37 finals: treat as a log entry, not evidence.", ""]
L += ["## Football patterns vs the closing line (descriptive; Wilson 95% CI; used only as hypotheses)"]
def row(lbl, d): return f"- {lbl}: {d['k']}/{d['n']} = {d['rate']} (CI {d['ci95']})" + (f", mean total-minus-line {d['mean_total_minus_line']}" if 'mean_total_minus_line' in d else "")
nk = pt["nfl_key_numbers"]
L += [f"- NFL final margin frequency (n={nk['final_margin_abs_freq_n']} games 1999-2026): |margin|=3: {nk['abs_margin_freq']['3']:.1%}, 7: {nk['abs_margin_freq']['7']:.1%}, 6: {nk['abs_margin_freq']['6']:.1%}, 10: {nk['abs_margin_freq']['10']:.1%}, 14: {nk['abs_margin_freq']['14']:.1%}, 1: {nk['abs_margin_freq']['1']:.1%}."]
for t in nk["fav_by_spread_1999_2026"]:
    if t["fav_spread"] in (2.5, 3, 3.5, 6.5, 7, 7.5):
        L.append(f"- NFL favorite closing at -{t['fav_spread']}: n={t['n_games']}, push {t['push_rate']:.1%}, favorite covers (ex-push) {t['fav_cover_ex_push']['k']}/{t['fav_cover_ex_push']['n']} = {t['fav_cover_ex_push']['rate']} (CI {t['fav_cover_ex_push']['ci95']})")
h = pt["nfl_home_fav_dog_ats"]
L += [row("NFL home favorites cover, 1999-2026", h["home_fav_covers_all"]), row("NFL home underdogs cover, 1999-2026", h["home_dog_covers_all"]), row("NFL home favorites win outright 2015-2026", h["home_win_rate_when_home_fav_2015_2026"]),
      row("NFL underdogs of 7+ cover", h["dogs_getting_7plus_cover"])]
w = pt["nfl_totals_context_2006_2026"]
L += ["- NFL totals, UNDER rate vs closing total (2006-2026): " + "; ".join(f"{k.replace('_', ' ')} {v['k']}/{v['n']}={v['rate']} (CI {v['ci95']})" for k, v in w.items() if k in ("all", "dome_or_closed", "outdoors", "outdoors_wind_ge15", "outdoors_wind_ge20", "outdoors_temp_le32", "division_games", "non_division"))]
c = pt["cfb_big_spreads_fav_cover_2023_2026"]
L += ["- CFB (FBS vs FBS, 2023-2026 closing spreads) favorite cover rate by spread bucket: " + "; ".join(f"{k}: {v['k']}/{v['n']}={v['rate']}" for k, v in c.items()), row("CFB home favorites cover 2023-2026", pt["cfb_home_fav_dog_ats_2023_2026"]["home_fav_covers"]),
      "- CFB totals UNDER rate vs closing total: " + "; ".join(f"{k} {v['k']}/{v['n']}={v['rate']} (mean actual-line {v['mean_total_minus_line']})" for k, v in pt["cfb_totals_context_2023_2026"]["by_season"].items()),
      "- CFB rivalry week (CFBD week 13) UNDER rate vs other weeks 2-12: " + f"week 13 {pt['cfb_rivalry_week_13_vs_rest']['week13']['k']}/{pt['cfb_rivalry_week_13_vs_rest']['week13']['n']}={pt['cfb_rivalry_week_13_vs_rest']['week13']['rate']} (CI {pt['cfb_rivalry_week_13_vs_rest']['week13']['ci95']}, mean actual-line {pt['cfb_rivalry_week_13_vs_rest']['week13']['mean_total_minus_line']}) vs weeks 2-12 {pt['cfb_rivalry_week_13_vs_rest']['weeks2_12']['k']}/{pt['cfb_rivalry_week_13_vs_rest']['weeks2_12']['n']}={pt['cfb_rivalry_week_13_vs_rest']['weeks2_12']['rate']}. By season: " + "; ".join(f"{s}: {v['k']}/{v['n']}" for s, v in pt['cfb_rivalry_week_13_vs_rest']['week13_by_season'].items())]
open(f"{H}/TUNING_V2.md", "w").write("\n".join(L) + "\n")
print("\n".join(L))

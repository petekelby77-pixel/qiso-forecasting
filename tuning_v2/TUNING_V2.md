# Rock City Read / QISO tuning v2 - NFL & CFB (sides, spreads, totals)

Version `v2-market-shrink-2026-11-28`. Originals untouched: new code lives in `tuning_v2/`, output is `picks-v2-<date>.csv`, flag in `tuning_v2/config/tuning_v2.json` (`enabled`, or env `QISO_TUNING=off`).

Method: walk-forward replica of the QISO v11 score model (imports `qiso.features.build_features`, `qiso.score_model.fit/COLS` unchanged; Ridge on Elo + last-5 form + rest), refit before every (season, week) block on games dated earlier. Market comparison uses CLOSING spread/total from nflverse (NFL 1999-2026) and CFBD/ESPN odds (CFB FBS-vs-FBS; spreads sparse before 2023: ~100/season, ~880-950/season 2023-26). Market win prob = logistic fit of home win on closing spread, fit on the TUNE period only. Periods: NFL tune 2003-2019 / valid 2020-2022 / holdout 2023-2026YTD; CFB tune 2014-2024 / valid 2025 / holdout 2026YTD (through Nov 26). Holdout was scored once after the weights were chosen on tune+valid. Limitation: the market side is a spread-implied probability, not the sportsbook moneyline no-vig the live dashboard uses.

## NFL sides (win probability)
| period | n games | Brier model (v1 raw) | Brier market | model - market | Brier v2 (shrunk) | v2 - market | acc model | acc market | MAE margin model | MAE margin market |
|---|---|---|---|---|---|---|---|---|---|---|
| tune | 4530 | 0.22061 | 0.21094 | +0.00967 | 0.21089 | -0.00005 | 0.6514 | 0.668 | 10.801 | 10.432 |
| valid | 834 | 0.2268 | 0.20991 | +0.01689 | 0.2101 | +0.00019 | 0.6271 | 0.6523 | 10.222 | 9.765 |
| holdout | 1021 | 0.22031 | 0.21006 | +0.01025 | 0.21 | -0.00006 | 0.6425 | 0.6797 | 10.176 | 9.737 |

Shrink weight w (logit space, p' = market + w x (model - market)) chosen on tune+valid log loss over 5364 games: **w = 0.05**. Log loss by w on tune+valid: {'0.0': 0.60895, '0.1': 0.60901, '0.2': 0.60957, '0.3': 0.61064, '0.5': 0.61435, '0.75': 0.62201, '1.0': 0.63311}.

Does the model's disagreement carry information? OLS of actual margin on [closing margin, model-minus-market]: tune: n=4530 coef=0.096 (se 0.061); valid: n=834 coef=0.079 (se 0.146); holdout: n=1021 coef=0.144 (se 0.124) (1.0 would mean the model is as good as the line plus extra; ~0 means no added information).

### Spread (ATS) on model-vs-line disagreement (hit = model's side covers; pushes excluded; breakeven at -110 = 52.4%)
| period | edge >= 3 pts: n | hit | 95% CI | flat -110 ROI |
|---|---|---|---|---|
| tune | 1575 | 0.519 | [0.494, 0.543] | -0.01 |
| valid | 326 | 0.534 | [0.48, 0.587] | +0.019 |
| holdout | 353 | 0.513 | [0.461, 0.564] | -0.021 |

### Totals (hit = model's side of the closing total; pushes excluded)
| period | edge >= 4 pts: n | hit | 95% CI | over picks (n, hit) | under picks (n, hit) | base over rate (n) |
|---|---|---|---|---|---|---|
| tune | 1193 | 0.525 | [0.496, 0.553] | 552, 0.538 | 641, 0.513 | 0.497 (4465) |
| valid | 219 | 0.511 | [0.446, 0.577] | 66, 0.424 | 153, 0.549 | 0.469 (827) |
| holdout | 234 | 0.47 | [0.407, 0.534] | 144, 0.465 | 90, 0.478 | 0.51 (1016) |

Regression of (actual total - line) on (model total - line): tune: n=4465 coef=0.097 (se 0.056); valid: n=827 coef=-0.075 (se 0.137); holdout: n=1016 coef=-0.08 (se 0.121)

## CFB sides (win probability)
| period | n games | Brier model (v1 raw) | Brier market | model - market | Brier v2 (shrunk) | v2 - market | acc model | acc market | MAE margin model | MAE margin market |
|---|---|---|---|---|---|---|---|---|---|---|
| tune | 1564 | 0.19493 | 0.1763 | +0.01863 | 0.1762 | -0.00010 | 0.7091 | 0.7199 | 13.457 | 11.973 |
| valid | 808 | 0.18688 | 0.17516 | +0.01172 | 0.17454 | -0.00062 | 0.7116 | 0.7339 | 13.151 | 11.847 |
| holdout | 698 | 0.19356 | 0.17299 | +0.02058 | 0.17318 | +0.00019 | 0.7106 | 0.745 | 13.471 | 11.675 |

Shrink weight w (logit space, p' = market + w x (model - market)) chosen on tune+valid log loss over 2372 games: **w = 0.1**. Log loss by w on tune+valid: {'0.0': 0.52057, '0.1': 0.52012, '0.2': 0.52058, '0.3': 0.522, '0.5': 0.52788, '0.75': 0.54141, '1.0': 0.56252}.

Does the model's disagreement carry information? OLS of actual margin on [closing margin, model-minus-market]: tune: n=1564 coef=0.052 (se 0.051); valid: n=808 coef=0.072 (se 0.074); holdout: n=698 coef=-0.034 (se 0.071) (1.0 would mean the model is as good as the line plus extra; ~0 means no added information).

### Spread (ATS) on model-vs-line disagreement (hit = model's side covers; pushes excluded; breakeven at -110 = 52.4%)
| period | edge >= 3 pts: n | hit | 95% CI | flat -110 ROI |
|---|---|---|---|---|
| tune | 1052 | 0.509 | [0.478, 0.539] | -0.029 |
| valid | 558 | 0.534 | [0.493, 0.575] | +0.02 |
| holdout | 476 | 0.498 | [0.453, 0.543] | -0.049 |

### Totals (hit = model's side of the closing total; pushes excluded)
| period | edge >= 4 pts: n | hit | 95% CI | over picks (n, hit) | under picks (n, hit) | base over rate (n) |
|---|---|---|---|---|---|---|
| tune | 828 | 0.554 | [0.52, 0.588] | 637, 0.542 | 191, 0.597 | 0.517 (1569) |
| valid | 348 | 0.52 | [0.468, 0.572] | 276, 0.511 | 72, 0.556 | 0.484 (808) |
| holdout | 272 | 0.489 | [0.43, 0.548] | 237, 0.506 | 35, 0.371 | 0.491 (698) |

Regression of (actual total - line) on (model total - line): tune: n=1569 coef=0.228 (se 0.069); valid: n=808 coef=0.179 (se 0.126); holdout: n=698 coef=-0.09 (se 0.147)

## Adopted in v2 (what changed)
- Probabilities: model shrunk toward no-vig market in logit space, w = {'nfl': 0.05, 'cfb': 0.1} (NFL, CFB). Raw v1 model is **worse than the market on every period** (Brier +0.010 to +0.021), so v2 is essentially the market with a small model nudge. Honest result: v2 recovers market-level calibration; it does **not** create an edge (holdout v2 - market is within +/-0.0002).
- ATS policy = PASS and totals policy = PASS for NFL/CFB: no tier clears breakeven out of sample; tier A/B/C labels are not trusted. v1 leans are still logged as *shadow* predictions in the tracker so the evidence keeps accumulating.
- Injury handling: `key_player_out` -> w = 0 (pure market). Injury lists that merely name players are shown (LISTED) but do not change w. No historical injury data exists in the repo, so this rule is a safety rule, not a backtested one.
- Other sports (NBA, CBB, NHL, soccer): passthrough, labelled UNVALIDATED (not backtested here).
- Data finding: the live NFL model is trained on only ~286 games (`data/qiso_history/nfl.csv`) while 7,444 games (1999-2026) with lines/weather exist in `/workspace/sports-prediction/historical/nfl_games.csv`; the replica trained on full history is used for the NFL slate card (`tuning_v2/nfl_slate.py`) and shows much less extreme probabilities than the live v1 NFL numbers (e.g. NE@LAC live v1 home 16% vs full-history 40% vs market 39%).

## Today (2026-11-28, pulled 2026-11-28 16:24 PT) - settled CFB picks from the live export
- n final = 37. Side picks: 30/37 = 0.811 (95% CI [0.658, 0.905]); market favorite won 29/37, model favorite 30/37.
- Brier: model 0.1599, market 0.1578, v2 (w=0.10) 0.1564 (n=37; far too small to conclude anything).
- ATS leans: 18/37 = 0.486 (CI [0.334, 0.641]); edge>=5 pts: 9/18.
- Totals picks: 22/37 = 0.595 (CI [0.435, 0.737]); by tier {'A': {'n': 5, 'hit': 2}, 'B': {'n': 15, 'hit': 10}, 'C': {'n': 17, 'hit': 10}}; actual over rate 0.541, mean actual-minus-line 1.42 pts. Model total MAE 11.34 vs market 11.5.
- Caveat: games still in progress/unplayed are excluded; the day is not over. Today's CFB sample is n=37 finals: treat as a log entry, not evidence.

## Football patterns vs the closing line (descriptive; Wilson 95% CI; used only as hypotheses)
- NFL final margin frequency (n=7444 games 1999-2026): |margin|=3: 15.2%, 7: 9.0%, 6: 6.0%, 10: 5.5%, 14: 4.9%, 1: 4.1%.
- NFL favorite closing at -2.5: n=550, push 0.0%, favorite covers (ex-push) 263/550 = 0.478 (CI [0.437, 0.52])
- NFL favorite closing at -3: n=1184, push 9.1%, favorite covers (ex-push) 517/1076 = 0.48 (CI [0.451, 0.51])
- NFL favorite closing at -3.5: n=705, push 0.0%, favorite covers (ex-push) 352/705 = 0.499 (CI [0.462, 0.536])
- NFL favorite closing at -6.5: n=350, push 0.0%, favorite covers (ex-push) 164/350 = 0.469 (CI [0.417, 0.521])
- NFL favorite closing at -7: n=500, push 7.0%, favorite covers (ex-push) 232/465 = 0.499 (CI [0.454, 0.544])
- NFL favorite closing at -7.5: n=297, push 0.0%, favorite covers (ex-push) 141/297 = 0.475 (CI [0.419, 0.531])
- NFL home favorites cover, 1999-2026: 2269/4702 = 0.483 (CI [0.468, 0.497])
- NFL home underdogs cover, 1999-2026: 1259/2509 = 0.502 (CI [0.482, 0.521])
- NFL home favorites win outright 2015-2026: 1326/1989 = 0.667 (CI [0.646, 0.687])
- NFL underdogs of 7+ cover: 1132/2184 = 0.518 (CI [0.497, 0.539])
- NFL totals, UNDER rate vs closing total (2006-2026): all 2768/5520=0.501 (CI [0.488, 0.515]); dome or closed 711/1478=0.481 (CI [0.456, 0.507]); outdoors 1997/3924=0.509 (CI [0.493, 0.525]); outdoors wind ge15 259/459=0.564 (CI [0.519, 0.609]); outdoors wind ge20 63/116=0.543 (CI [0.453, 0.631]); outdoors temp le32 128/278=0.46 (CI [0.403, 0.519]); division games 1020/1973=0.517 (CI [0.495, 0.539]); non division 1748/3547=0.493 (CI [0.476, 0.509])
- CFB (FBS vs FBS, 2023-2026 closing spreads) favorite cover rate by spread bucket: 0-3: 292/613=0.476; 3.5-7: 399/803=0.497; 7.5-14: 398/802=0.496; 14.5-21: 224/451=0.497; 21.5-28: 111/227=0.489; 28.5+: 77/157=0.49
- CFB home favorites cover 2023-2026: 944/1899 = 0.497 (CI [0.475, 0.52])
- CFB totals UNDER rate vs closing total: 2023 369/763=0.484 (mean actual-line 1.57); 2024 381/794=0.48 (mean actual-line 1.56); 2025 417/808=0.516 (mean actual-line 0.14); 2026 355/698=0.509 (mean actual-line 0.41)
- CFB rivalry week (CFBD week 13) UNDER rate vs other weeks 2-12: week 13 82/190=0.432 (CI [0.363, 0.503], mean actual-line 3.9) vs weeks 2-12 1203/2416=0.498. By season: 2023: 24/65; 2024: 26/62; 2025: 31/60; 2026: 1/3

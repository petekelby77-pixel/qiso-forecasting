"""QISO totals v2: opponent-adjusted offence/defence scoring ratings for game totals.

Model (per sport, date-batched, strictly pregame):
  home_pts = mu + hfa/2 + off[home] + def[away]
  away_pts = mu - hfa/2 + off[away] + def[home]          (hfa = 0 at neutral sites)
After each date's results: off/def move by eta * error (recency weighting), then shrink toward
the league mean by factor (1 - lam). Teams idle > 45 days keep only `carry` of their ratings
(off-season regression). mu and hfa are slow EWMAs. A second stage adds a linear rest
adjustment (back-to-back / short rest per side) fitted on training residuals only.
Pace: the ESPN archive has no possessions, so pace is captured implicitly by off+def.
Injury adjustment (live only, not validated - no historical injury archive): see INJURY_POINTS.
"""
from collections import defaultdict
from math import erf, sqrt

import numpy as np
import pandas as pd

VERSION = 'QISO totals v2 (off/def ratings + rest + injury adj) 2026-11-28'
GRID = {'eta': [0.01, 0.02, 0.04, 0.07, 0.10], 'lam': [0.0, 0.01, 0.03], 'mu_rate': [0.01, 0.03]}
CARRY = 0.6
# Points removed from a team's projected score per key absence (documented, deliberately small):
INJURY_POINTS = {'nfl': {'QB': 2.5}, 'cfb': {'QB': 2.5}, 'nba': {'STAR': 2.0}}
INJURY_CAP = {'nba': 2}  # at most two NBA stars counted per team
TIER_EDGE = {'A': 0.12, 'B': 0.06}  # |P(over) - 0.5| thresholds for confidence tiers


def _neutral(x):
    return str(x).lower() in ('true', '1', '1.0')


def ratings(games, eta, lam, carry=CARRY, mu_rate=0.01):
    """Pregame projections for every row of `games` (completed rows also update the state)."""
    g = games.copy()
    g['date'] = pd.to_datetime(g.date).dt.normalize()
    g = g.sort_values(['date'], kind='mergesort').reset_index()
    off, dfn = defaultdict(float), defaultdict(float)
    last, rest = {}, {}
    done = g.dropna(subset=['home_score', 'away_score'])
    mu = float(((done.home_score + done.away_score) / 2).head(50).mean()) if len(done) else 0.0
    hfa, n = 0.0, 0
    out = np.full((len(g), 4), np.nan)  # home_pts, away_pts, home_rest, away_rest
    for day, batch in g.groupby('date', sort=True):
        updates = []
        for i, r in batch.iterrows():
            h, a = r.home_team, r.away_team
            rs, f = [], {}
            for t in (h, a):
                gap = (day - last[t]).days if t in last else 99
                f[t] = carry if gap > 45 else 1.0  # off-season regression (committed only when the game is played)
                rs.append(min(gap, 14))
            adv = 0.0 if _neutral(r.get('neutral_site', False)) else hfa
            ph = mu + adv / 2 + f[h] * off[h] + f[a] * dfn[a]
            pa = mu - adv / 2 + f[a] * off[a] + f[h] * dfn[h]
            out[i] = (ph, pa, rs[0], rs[1])
            if pd.notna(r.home_score) and pd.notna(r.away_score):
                updates.append((h, a, float(r.home_score) - ph, float(r.away_score) - pa, r, f))
        for h, a, eh, ea, r, f in updates:
            for t in (h, a):
                off[t] *= f[t]; dfn[t] *= f[t]
            off[h] += eta * eh; dfn[a] += eta * eh
            off[a] += eta * ea; dfn[h] += eta * ea
            for t in (h, a):
                off[t] *= (1 - lam); dfn[t] *= (1 - lam)
                last[t] = day
            rate = 1 / (n + 1) if n < 100 else mu_rate
            mu += rate * ((float(r.home_score) + float(r.away_score)) / 2 - mu)
            if not _neutral(r.get('neutral_site', False)):
                hfa += rate * (float(r.home_score) - float(r.away_score) - hfa)
            n += 1
    res = pd.DataFrame(out, columns=['pred_home', 'pred_away', 'home_rest', 'away_rest'], index=g['index'])
    return res.sort_index()


def rest_features(df):
    return np.column_stack([(df.home_rest <= 1).astype(float), (df.away_rest <= 1).astype(float),
                            (df.home_rest == 2).astype(float), (df.away_rest == 2).astype(float)])


def fit_rest(train_df, residual):
    X = np.column_stack([np.ones(len(train_df)), rest_features(train_df)])
    lam = 5.0 * np.eye(X.shape[1]); lam[0, 0] = 0
    return np.linalg.solve(X.T @ X + lam, X.T @ residual)


def apply_rest(df, beta):
    return beta[0] + rest_features(df) @ beta[1:]


def split_index(completed_dates, frac=0.25):
    """Same split rule as qiso.score_model.validate: last 25% of completed games (by date) = test."""
    dates = completed_dates.sort_values().reset_index(drop=True)
    return dates.iloc[-max(40, len(dates) // 4)]


def select_params(games, cutoff):
    """Grid search on the training period only (prequential MAE on dates before cutoff)."""
    best = None
    done = games.dropna(subset=['home_score', 'away_score'])
    for eta in GRID['eta']:
        for lam in GRID['lam']:
            for mu_rate in GRID['mu_rate']:
                p = ratings(done[pd.to_datetime(done.date) < cutoff], eta, lam, mu_rate=mu_rate)
                tr = done[pd.to_datetime(done.date) < cutoff].join(p)
                tr = tr.iloc[len(tr) // 3:]  # skip warm-up third
                mae = float(np.abs(tr.pred_home + tr.pred_away - tr.home_score - tr.away_score).mean())
                if best is None or mae < best[0]:
                    best = (mae, eta, lam, mu_rate)
    return {'eta': best[1], 'lam': best[2], 'mu_rate': best[3], 'train_mae': best[0]}


def p_over(pred_total, line, sd):
    return 0.5 * (1 - erf((line - pred_total) / (sd * sqrt(2))))


def tier(p):
    e = abs(p - 0.5)
    return 'A' if e >= TIER_EDGE['A'] else 'B' if e >= TIER_EDGE['B'] else 'C'

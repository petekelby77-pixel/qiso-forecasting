"""QISO Totals Model v3: Pace + Efficiency + Rest + Injury + Selective Extreme-Line Filter.

Strictly pregame, date-batched, zero data leakage:
  1. Explicit team tempo/pace rating pace[t] updated on total scoring error alongside
     opponent-adjusted off[t] and dfn[t] efficiency ratings, with off-season carry regression.
  2. Linear rest adjustment fitted on training residuals only (date < cutoff).
  3. Capped live injury adjustments (reusing documented INJURY_POINTS / INJURY_CAP).
  4. Selective Extreme-Line Filter: computes strictly trailing pregame z-score of
     market_total vs prior completed games' market totals (grouped by date so same-day
     games never peek at each other). The threshold |z| >= z_thresh is selected on
     training data ONLY and evaluated strictly out-of-sample on the holdout test split.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd

from qiso import totals_model as tm

VERSION = 'QISO totals v3 (pace + off/def + rest + injury + extreme-line filter) 2026-12-19'
BREAKEVEN_110 = 110.0 / 210.0
V3_GRID = {
    'eta': [0.02, 0.04, 0.07],
    'lam': [0.01, 0.03],
    'pace_eta': [0.02, 0.04],
    'pace_w': [0.25, 0.40],
}
Z_CANDIDATES = [0.50, 0.75, 1.00, 1.25, 1.50]


def ratings_v3(
    games: pd.DataFrame,
    eta: float = 0.04,
    lam: float = 0.01,
    pace_eta: float = 0.04,
    pace_w: float = 0.35,
    carry: float = tm.CARRY,
    mu_rate: float = 0.02,
) -> pd.DataFrame:
    """Strictly pregame projections combining off/def efficiency with explicit tempo/pace."""
    g = games.copy()
    g['date'] = pd.to_datetime(g.date).dt.normalize()
    g = g.sort_values(['date'], kind='mergesort').reset_index()
    off, dfn, pace = defaultdict(float), defaultdict(float), defaultdict(float)
    last: Dict[Any, pd.Timestamp] = {}
    done = g.dropna(subset=['home_score', 'away_score'])
    mu = float(((done.home_score + done.away_score) / 2).head(50).mean()) if len(done) else 0.0
    hfa, n = 0.0, 0
    out = np.full((len(g), 6), np.nan)
    for day, batch in g.groupby('date', sort=True):
        updates = []
        for i, r in batch.iterrows():
            h, a = r.home_team, r.away_team
            rs, f = [], {}
            for t in (h, a):
                gap = (day - last[t]).days if t in last else 99
                f[t] = carry if gap > 45 else 1.0
                rs.append(min(gap, 14))
            adv = 0.0 if tm._neutral(r.get('neutral_site', False)) else hfa
            ph_eff = mu + adv / 2 + f[h] * off[h] + f[a] * dfn[a]
            pa_eff = mu - adv / 2 + f[a] * off[a] + f[h] * dfn[h]
            p_sum = f[h] * pace[h] + f[a] * pace[a]
            ph = ph_eff + 0.5 * pace_w * p_sum
            pa = pa_eff + 0.5 * pace_w * p_sum
            out[i] = (ph, pa, rs[0], rs[1], p_sum, ph + pa)
            if pd.notna(r.home_score) and pd.notna(r.away_score):
                tot_err = (float(r.home_score) + float(r.away_score)) - (2.0 * mu + p_sum)
                updates.append((h, a, float(r.home_score) - ph_eff, float(r.away_score) - pa_eff, tot_err, r, f))
        for h, a, eh, ea, te, r, f in updates:
            for t in (h, a):
                off[t] *= f[t]; dfn[t] *= f[t]; pace[t] *= f[t]
            off[h] += eta * eh; dfn[a] += eta * eh
            off[a] += eta * ea; dfn[h] += eta * ea
            pace[h] += pace_eta * te; pace[a] += pace_eta * te
            for t in (h, a):
                off[t] *= (1 - lam); dfn[t] *= (1 - lam); pace[t] *= (1 - lam)
                last[t] = day
            rate = 1 / (n + 1) if n < 100 else mu_rate
            mu += rate * ((float(r.home_score) + float(r.away_score)) / 2 - mu)
            if not tm._neutral(r.get('neutral_site', False)):
                hfa += rate * (float(r.home_score) - float(r.away_score) - hfa)
            n += 1
    res = pd.DataFrame(
        out,
        columns=['pred_home', 'pred_away', 'home_rest', 'away_rest', 'pace_sum', 'raw_total'],
        index=g['index'],
    )
    return res.sort_index()


def trailing_market_z(df: pd.DataFrame, min_history: int = 20) -> pd.Series:
    """Strictly pregame trailing z-score of market_total vs prior dates' market totals."""
    d = df.copy()
    d['date'] = pd.to_datetime(d.date).dt.normalize()
    d = d.sort_values('date', kind='mergesort')
    z = np.full(len(d), np.nan)
    vals = []
    pos_map = {idx: pos for pos, idx in enumerate(d.index)}
    for _, grp in d.groupby('date', sort=True):
        if len(vals) >= min_history:
            mu = float(np.mean(vals))
            sd = float(np.std(vals))
            if sd > 1e-6:
                for idx in grp.index:
                    mt = d.loc[idx, 'market_total']
                    if pd.notna(mt):
                        z[pos_map[idx]] = (float(mt) - mu) / sd
        for mt in grp['market_total'].dropna():
            vals.append(float(mt))
    return pd.Series(z, index=d.index).reindex(df.index)


def extreme_line_mask(z_series: pd.Series, z_thresh: float) -> pd.Series:
    """Boolean mask for games passing the selective extreme-line filter |z| >= z_thresh."""
    if z_thresh <= 0:
        return z_series.notna()
    return z_series.notna() & (z_series.abs() >= float(z_thresh))


def ou_metrics(df: pd.DataFrame, pred_col: str) -> Dict[str, Any]:
    sub = df.dropna(subset=[pred_col, 'market_total', 'actual_total'])
    sub = sub[(sub[pred_col] != sub.market_total) & (sub.actual_total != sub.market_total)]
    n = len(sub)
    if n == 0:
        return {'n': 0, 'wins': 0, 'losses': 0, 'hit_rate': None, 'roi_110': None}
    wins = int((((sub[pred_col] > sub.market_total) & (sub.actual_total > sub.market_total)) |
                ((sub[pred_col] < sub.market_total) & (sub.actual_total < sub.market_total))).sum())
    losses = n - wins
    units = wins * (100.0 / 110.0) - losses
    return {
        'n': n,
        'wins': wins,
        'losses': losses,
        'hit_rate': round(wins / n, 4),
        'roi_110': round(units / n, 4),
    }


def select_v3_params(games: pd.DataFrame, cutoff: pd.Timestamp) -> Dict[str, Any]:
    """Grid search pace + off/def hyperparameters strictly on training dates (< cutoff)."""
    done = games.dropna(subset=['home_score', 'away_score']).copy()
    done['date'] = pd.to_datetime(done.date).dt.normalize()
    tr_games = done[done.date < cutoff]
    best = None
    for eta in V3_GRID['eta']:
        for lam in V3_GRID['lam']:
            for pace_eta in V3_GRID['pace_eta']:
                for pace_w in V3_GRID['pace_w']:
                    p = ratings_v3(tr_games, eta=eta, lam=lam, pace_eta=pace_eta, pace_w=pace_w)
                    tr = tr_games.join(p).iloc[len(tr_games) // 3:]
                    mae = float(np.abs(tr.raw_total - (tr.home_score + tr.away_score)).mean())
                    if best is None or mae < best[0]:
                        best = (mae, eta, lam, pace_eta, pace_w)
    return {
        'eta': best[1],
        'lam': best[2],
        'pace_eta': best[3],
        'pace_w': best[4],
        'train_mae': round(best[0], 4),
    }


def select_extreme_z_threshold(
    train_df: pd.DataFrame,
    pred_col: str = 'v3_total',
    min_train_picks: int = 15,
) -> Dict[str, Any]:
    """Choose |z| threshold strictly on training games with market_total & mkt_z."""
    tr = train_df.dropna(subset=[pred_col, 'market_total', 'actual_total', 'mkt_z'])
    best: Tuple[float, float, int] = (0.75, -1.0, 0)
    grid_summary = {}
    for zt in Z_CANDIDATES:
        sub = tr[extreme_line_mask(tr['mkt_z'], zt)]
        m = ou_metrics(sub, pred_col)
        grid_summary[str(zt)] = m
        if m['n'] >= min_train_picks and m['hit_rate'] is not None and m['hit_rate'] > best[1]:
            best = (zt, m['hit_rate'], m['n'])
    return {
        'z_thresh': best[0],
        'train_hit_rate': None if best[1] < 0 else best[1],
        'train_n': best[2],
        'grid': grid_summary,
    }


def should_promote_v3(
    v3_sel_ou: Dict[str, Any],
    v3_all_mae: float,
    v2_mae: float,
    v1_mae: float,
    min_test_n: int = 30,
) -> Tuple[bool, str]:
    """Promote v3 ONLY if it genuinely passes out-of-sample validation."""
    hit = v3_sel_ou.get('hit_rate')
    n = v3_sel_ou.get('n', 0)
    roi = v3_sel_ou.get('roi_110')
    beats_mae = v3_all_mae < min(v2_mae, v1_mae)
    beats_breakeven = (hit is not None) and (hit > BREAKEVEN_110) and (n >= min_test_n) and (roi is not None and roi > 0)
    if beats_mae and beats_breakeven:
        return True, f'promote v3 (MAE {v3_all_mae:.3f} < v2 {v2_mae:.3f}/v1 {v1_mae:.3f}; OOS selective O/U {hit:.1%} on n={n})'
    reasons = []
    if not beats_mae:
        reasons.append(f'MAE {v3_all_mae:.3f} did not beat min(v2={v2_mae:.3f}, v1={v1_mae:.3f})')
    if not beats_breakeven:
        reasons.append(f'OOS selective O/U {0 if hit is None else hit:.1%} (n={n}) did not clear 52.38% breakeven')
    return False, 'experimental_only (' + '; '.join(reasons) + ')'


def apply_live_adjustments(
    sport: str,
    raw_total: float,
    home_team: str,
    away_team: str,
    merged_injuries=None,
    weather_conditions=None,
    game: str = '',
    log_weather: bool = False,
) -> Dict[str, Any]:
    """Combine Totals v3 raw projection with dual-source injury sync and outdoor NFL NWS weather."""
    from injury_sync import totals_v3_injury_points
    from weather_adjust import compute_weather_adjustment

    inj_h, reasons_h = totals_v3_injury_points(merged_injuries or [], sport, home_team)
    inj_a, reasons_a = totals_v3_injury_points(merged_injuries or [], sport, away_team)
    inj_delta = round(inj_h + inj_a, 2)
    after_inj = round(float(raw_total) + inj_delta, 2)

    weather_rec = None
    weather_delta = 0.0
    if (sport or '').lower() == 'nfl' and weather_conditions is not None:
        weather_rec = compute_weather_adjustment(
            home_team=home_team,
            raw_total=after_inj,
            conditions=weather_conditions,
            game=game,
            log=log_weather,
        )
        weather_delta = float(weather_rec['points_changed'])

    final_total = round(after_inj + weather_delta, 2)
    return {
        'raw_total': round(float(raw_total), 2),
        'injury_delta': inj_delta,
        'injury_reasons': reasons_h + reasons_a,
        'weather_delta': weather_delta,
        'weather_record': weather_rec,
        'final_total': final_total,
    }

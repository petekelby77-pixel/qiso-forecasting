"""Strictly Walk-Forward Out-of-Sample Validation: Totals v3 vs v2 vs v1 vs Market.

Zero test-set peeking:
  - Split: last 25% of completed games by date = holdout test set (identical to validate_totals.py).
  - v3 pace/off/def hyperparameters, rest regression beta, and selective extreme-line
    |z| threshold are ALL chosen strictly on training dates (< cutoff).
  - Evaluates v3 (all games), v3 (selective extreme-line filter), v2, v1, and Market on
    the unseen holdout test set across NFL, NBA, CFB, CBB, NHL.
  - Promotes use_v3=True ONLY where v3 strictly beats v2/v1 MAE AND clears 52.38% (-110)
    breakeven out-of-sample with n >= 30 and positive ROI.

Writes:
  reports/daily/audits/totals_v3_validation.json
  data/models/totals_v3.json
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

from qiso import totals_model as tm
from qiso import totals_v3 as tv3
from validate_totals import old_walk_forward

ROOT = Path(__file__).resolve().parent
SPORTS = ('nfl', 'nba', 'cfb', 'cbb', 'nhl')


def _load_market(sport: str) -> pd.DataFrame:
    p = ROOT / f'data/market_history/{sport}.csv'
    m = pd.read_csv(p, dtype={'event_id': str})
    m['market_total'] = pd.to_numeric(m['over_under'], errors='coerce')
    return m.dropna(subset=['market_total']).drop_duplicates('event_id')[['event_id', 'market_total']]


def validate_sport(sport: str) -> Dict[str, Any]:
    games = pd.read_csv(ROOT / f'data/espn_cache/{sport}.csv', dtype={'event_id': str}).dropna(subset=['home_score', 'away_score']).copy()
    games['date'] = pd.to_datetime(games.date).dt.normalize()
    cutoff = tm.split_index(games.date)
    mkt = _load_market(sport)
    games = games.merge(mkt, on='event_id', how='left')
    games['actual_total'] = games.home_score + games.away_score
    games['mkt_z'] = tv3.trailing_market_z(games)

    # 1. v3: select params & rest beta & extreme-line z threshold STRICTLY on train (< cutoff)
    v3_params = tv3.select_v3_params(games, cutoff)
    p3 = tv3.ratings_v3(
        games, eta=v3_params['eta'], lam=v3_params['lam'],
        pace_eta=v3_params['pace_eta'], pace_w=v3_params['pace_w'],
    )
    g = games.join(p3)
    tr3 = g[g.date < cutoff].iloc[len(g[g.date < cutoff]) // 3:]
    beta3 = tm.fit_rest(tr3, (tr3.actual_total - tr3.raw_total).to_numpy())
    g['v3_total'] = g.raw_total + tm.apply_rest(g, beta3)
    sd3 = float((tr3.actual_total - (tr3.raw_total + tm.apply_rest(tr3, beta3))).std())
    z_sel = tv3.select_extreme_z_threshold(g[g.date < cutoff], pred_col='v3_total')
    z_thresh = float(z_sel['z_thresh'])

    # 2. v2 baseline (same split, train-only params)
    v2_params = tm.select_params(games, cutoff)
    p2 = tm.ratings(games, v2_params['eta'], v2_params['lam'], mu_rate=v2_params['mu_rate'])
    g['v2_raw'] = p2.pred_home + p2.pred_away
    tr2 = g[g.date < cutoff].iloc[len(g[g.date < cutoff]) // 3:]
    beta2 = tm.fit_rest(tr2, (tr2.actual_total - tr2.v2_raw).to_numpy())
    g['v2_total'] = g.v2_raw + tm.apply_rest(g, beta2)

    # 3. v1 baseline (walk-forward score_model)
    v1_df = old_walk_forward(games, cutoff)
    g = g.join(v1_df[['old_total']].rename(columns={'old_total': 'v1_total'}))

    # 4. Out-of-sample evaluation on holdout test games with market_total
    te = g[(g.date >= cutoff) & g.market_total.notna()].copy()
    te_sel = te[tv3.extreme_line_mask(te['mkt_z'], z_thresh)].copy()

    def _mae(d: pd.DataFrame, col: str) -> float:
        sub = d.dropna(subset=[col, 'actual_total'])
        return round(float(np.abs(sub[col] - sub.actual_total).mean()), 3) if len(sub) else None

    v3_all_mae = _mae(te, 'v3_total')
    v2_all_mae = _mae(te, 'v2_total')
    v1_all_mae = _mae(te, 'v1_total')
    mkt_all_mae = _mae(te, 'market_total')

    v3_sel_ou = tv3.ou_metrics(te_sel, 'v3_total')
    use_v3, decision = tv3.should_promote_v3(v3_sel_ou, v3_all_mae, v2_all_mae, v1_all_mae)

    return {
        'sport': sport,
        'test_games_with_market': int(len(te)),
        'test_first_date': str(te.date.min().date()) if len(te) else None,
        'test_last_date': str(te.date.max().date()) if len(te) else None,
        'v3_params': v3_params,
        'v3_rest_beta': [round(float(b), 4) for b in beta3],
        'v3_residual_sd': round(sd3, 3),
        'extreme_line_filter': {
            'z_thresh': z_thresh,
            'train_hit_rate': z_sel['train_hit_rate'],
            'train_n': z_sel['train_n'],
            'test_selected_n': int(len(te_sel)),
            'pct_slate_filtered_out': round(100.0 * (1.0 - len(te_sel) / len(te)), 1) if len(te) else 0.0,
        },
        'oos_all_games': {
            'market_mae': mkt_all_mae,
            'v1_mae': v1_all_mae, 'v1_ou': tv3.ou_metrics(te, 'v1_total'),
            'v2_mae': v2_all_mae, 'v2_ou': tv3.ou_metrics(te, 'v2_total'),
            'v3_mae': v3_all_mae, 'v3_ou': tv3.ou_metrics(te, 'v3_total'),
        },
        'oos_selective_extreme_line': {
            'market_mae': _mae(te_sel, 'market_total'),
            'v3_mae': _mae(te_sel, 'v3_total'),
            'v3_ou': v3_sel_ou,
        },
        'use_v3': use_v3,
        'decision': decision,
    }


def run_all() -> Dict[str, Any]:
    results = {sp: validate_sport(sp) for sp in SPORTS}
    out = {
        'version': tv3.VERSION,
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'breakeven_110': round(tv3.BREAKEVEN_110, 4),
        'sports': results,
    }
    aud = ROOT / 'reports/daily/audits/totals_v3_validation.json'
    aud.parent.mkdir(parents=True, exist_ok=True)
    aud.write_text(json.dumps(out, indent=2), encoding='utf-8')

    cfg = {
        'version': tv3.VERSION,
        'generated_at_utc': out['generated_at_utc'],
        'sports': {
            sp: {
                'v3_params': r['v3_params'],
                'v3_rest_beta': r['v3_rest_beta'],
                'v3_residual_sd': r['v3_residual_sd'],
                'z_thresh': r['extreme_line_filter']['z_thresh'],
                'use_v3': r['use_v3'],
                'decision': r['decision'],
            }
            for sp, r in results.items()
        },
    }
    mod = ROOT / 'data/models/totals_v3.json'
    mod.parent.mkdir(parents=True, exist_ok=True)
    mod.write_text(json.dumps(cfg, indent=2), encoding='utf-8')
    return out


if __name__ == '__main__':
    res = run_all()
    for sp, r in res['sports'].items():
        all_g = r['oos_all_games']
        sel = r['oos_selective_extreme_line']
        f = r['extreme_line_filter']
        print(f"{sp.upper():4s} | n={r['test_games_with_market']:4d} | mkt={all_g['market_mae']} v1={all_g['v1_mae']} v2={all_g['v2_mae']} v3={all_g['v3_mae']} | sel(z>={f['z_thresh']}, -{f['pct_slate_filtered_out']}%) n={f['test_selected_n']} O/U={sel['v3_ou']['hit_rate']} ROI={sel['v3_ou']['roi_110']} | use_v3={r['use_v3']}")

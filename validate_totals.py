"""Out-of-sample comparison: QISO totals v2 (ratings) vs the v1 score model totals (walk-forward).

Split: last 25% of completed games by date are the test set (same rule as score_model.validate).
v2 hyperparameters and rest coefficients are chosen on the training period only. v1 is refit on
all prior games before every test date (its production behaviour), so both are strictly pregame.
Market totals (ESPN pickcenter, fetched by fetch_market_history.py) are used only for scoring.
Writes reports/daily/audits/totals_validation.json and data/models/totals_v2.json.
"""
import argparse, json
from pathlib import Path

import numpy as np
import pandas as pd

from daily_qiso import dataset
from qiso import totals_model as tm
from qiso.score_model import prepare_features, fit, COLS

ROOT = Path(__file__).resolve().parent


def old_walk_forward(games, cutoff):
    rows = prepare_features(games)
    rows['date'] = pd.to_datetime(rows.date)
    preds = pd.Series(np.nan, index=rows.index)
    for day in sorted(rows.loc[rows.date >= cutoff, 'date'].unique()):
        train = rows[rows.date < day]
        m = fit(train)
        idx = rows.index[rows.date == day]
        preds.loc[idx] = np.maximum(m.predict(rows.loc[idx, COLS]), 0).sum(axis=1)
    out = rows[['date', 'home_team', 'away_team']].assign(old_total=preds)
    return out


def ou_stats(df, col, line='market_total'):
    d = df.dropna(subset=[col, line])
    actual = d.home_score + d.away_score
    pick_over = d[col] > d[line]
    no_push = actual != d[line]
    decided = d[col] != d[line]
    m = no_push & decided
    hit = (pick_over[m] & (actual[m] > d[line][m])) | (~pick_over[m] & (actual[m] < d[line][m]))
    return {'n': int(m.sum()), 'hit_rate': None if not m.sum() else round(float(hit.mean()), 4)}


def validate(sport, history_dir=ROOT / 'data/espn_cache'):
    games = dataset(Path(history_dir) / f'{sport}.csv', sport).dropna(subset=['home_score', 'away_score']).reset_index(drop=True)
    cutoff = tm.split_index(games.date)
    params = tm.select_params(games, cutoff)
    p = tm.ratings(games, params['eta'], params['lam'], mu_rate=params['mu_rate'])
    g = games.join(p)
    g['raw_total'] = g.pred_home + g.pred_away
    g['actual_total'] = g.home_score + g.away_score
    train = g[g.date < cutoff].iloc[len(g[g.date < cutoff]) // 3:]
    beta = tm.fit_rest(train, (train.actual_total - train.raw_total).to_numpy())
    g['new_total'] = g.raw_total + tm.apply_rest(g, beta)
    sd = float((train.actual_total - (train.raw_total + tm.apply_rest(train, beta))).std())
    old = old_walk_forward(games, cutoff)
    g['old_total'] = old['old_total'].values
    test = g[g.date >= cutoff].copy()
    mh = ROOT / f'data/market_history/{sport}.csv'
    if mh.exists():
        m = pd.read_csv(mh, dtype={'event_id': str})
        m['market_total'] = pd.to_numeric(m.over_under, errors='coerce')
        test = test.merge(m[['event_id', 'market_total']], on='event_id', how='left')
    else:
        test['market_total'] = np.nan
    res = {'sport': sport, 'test_games': len(test), 'test_first_date': str(test.date.min().date()),
           'test_last_date': str(test.date.max().date()), 'params': params, 'rest_beta': [round(float(b), 3) for b in beta],
           'residual_sd': round(sd, 3)}
    for name in ('old_total', 'new_total'):
        err = test[name] - test.actual_total
        res[name.replace('_total', '')] = {'mae': round(float(err.abs().mean()), 3), 'bias': round(float(err.mean()), 3),
                                           'pred_sd': round(float(test[name].std()), 3),
                                           'corr_actual': round(float(np.corrcoef(test[name], test.actual_total)[0, 1]), 4),
                                           'ou_vs_market': ou_stats(test, name)}
    wm = test.dropna(subset=['market_total'])
    res['market'] = {'games_with_line': len(wm),
                     'mae': None if wm.empty else round(float((wm.market_total - wm.actual_total).abs().mean()), 3),
                     'pred_sd': None if wm.empty else round(float(wm.market_total.std()), 3)}
    if len(wm):
        wm = wm.assign(p=[tm.p_over(t, l, sd) for t, l in zip(wm.new_total, wm.market_total)])
        wm['tier'] = wm.p.map(tm.tier)
        res['new_tiers'] = {t: ou_stats(wm[wm.tier == t], 'new_total') for t in 'ABC'}
        wm['old_tier'] = [tm.tier(tm.p_over(t, l, sd)) for t, l in zip(wm.old_total, wm.market_total)]
        res['old_tiers'] = {t: ou_stats(wm[wm.old_tier == t], 'old_total') for t in 'ABC'}
        res['new']['mae_same_games'] = round(float((wm.new_total - wm.actual_total).abs().mean()), 3)
        res['old']['mae_same_games'] = round(float((wm.old_total - wm.actual_total).abs().mean()), 3)
    o, n = res['old'], res['new']
    better_mae = n['mae'] < o['mae']
    ho, hn = o['ou_vs_market']['hit_rate'], n['ou_vs_market']['hit_rate']
    hit_ok = ho is None or hn is None or o['ou_vs_market']['n'] < 50 or hn >= ho
    res['use_v2'] = bool(better_mae and hit_ok)
    res['decision'] = ('switch to v2' if res['use_v2'] else 'keep v1') + f" (MAE v2 {n['mae']} vs v1 {o['mae']}; O/U hit v2 {hn} vs v1 {ho})"
    return res


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--sports', nargs='+', default=['nfl', 'nba', 'cfb', 'cbb', 'nhl', 'soccer'])
    a = p.parse_args()
    results = {}
    for s in a.sports:
        results[s] = validate(s)
        print(s, results[s]['decision'], flush=True)
    out = ROOT / 'reports/daily/audits/totals_validation.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2))
    models = ROOT / 'data/models'; models.mkdir(parents=True, exist_ok=True)
    (models / 'totals_v2.json').write_text(json.dumps({'version': tm.VERSION, 'sports': {
        s: {k: r.get(k) for k in ('params', 'rest_beta', 'residual_sd', 'use_v2', 'decision', 'new_tiers', 'old_tiers')} for s, r in results.items()}}, indent=2))
    print(out)


if __name__ == '__main__':
    main()

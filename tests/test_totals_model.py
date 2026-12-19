"""SYNTHETIC fixtures only: checks totals v2 mechanics, not real-world accuracy."""
from datetime import date, timedelta
import numpy as np
import pandas as pd
from qiso import totals_model as tm
import totals_forecast as tf

def league(days=150, seed=0):
    rng = np.random.default_rng(seed); teams = [str(i) for i in range(10)]
    attack = {t: (12 if t == '0' else 0) for t in teams}  # team 0 scores much more
    rows = []
    for d in range(days):
        day = date(2026, 1, 1) + timedelta(days=d)
        order = rng.permutation(teams)
        for k in range(0, 10, 2):
            h, a = order[k], order[k + 1]
            rows.append(dict(event_id=f's{d}{k}', date=str(day), sport='nba', home_team=h, away_team=a,
                             home_score=110 + attack[h] + rng.normal(0, 8), away_score=108 + attack[a] + rng.normal(0, 8), neutral_site=False))
    return pd.DataFrame(rows)

def test_ratings_learn_strong_offense_and_vary():
    g = league()
    p = tm.ratings(g, eta=0.07, lam=0.0)
    j = g.join(p).iloc[-200:]
    tot = j.pred_home + j.pred_away
    with0 = (j.home_team == '0') | (j.away_team == '0')
    assert tot[with0].mean() > tot[~with0].mean() + 6
    assert tot.std() > 3

def test_fixture_rows_do_not_update_state():
    g = league(60)
    fx = g.tail(5).assign(home_score=np.nan, away_score=np.nan, date='2026-12-31')
    a = tm.ratings(pd.concat([g, fx], ignore_index=True), 0.07, 0.0).tail(5)
    b = tm.ratings(pd.concat([g, fx.iloc[:1]], ignore_index=True), 0.07, 0.0).tail(1)
    assert np.isclose(a.iloc[0].pred_home, b.iloc[0].pred_home)

def test_select_params_uses_training_only():
    g = league(120)
    cutoff = tm.split_index(pd.to_datetime(g.date))
    sel = tm.select_params(g, cutoff)
    assert sel['eta'] in tm.GRID['eta'] and sel['lam'] in tm.GRID['lam']

def test_tiers_and_p_over():
    assert tm.tier(tm.p_over(50, 40, 10)) == 'A'
    assert tm.tier(0.53) == 'C' and tm.tier(0.43) == 'B'
    assert abs(tm.p_over(45, 45, 10) - 0.5) < 1e-9

def test_injury_adjustments_small_and_capped():
    now = pd.Timestamp.now(tz='UTC').isoformat()
    inj = pd.DataFrame([
        dict(team_id='1', player='Syn QB', position='QB', status='Out', updated=now),
        dict(team_id='1', player='Syn QB2', position='QB', status='Doubtful', updated=now),
        dict(team_id='2', player='Syn IR QB', position='QB', status='Injured Reserve', updated=now)])
    adj = tf.injury_adjustments('nfl', inj)
    assert adj == {'1': [-2.5, ['QB Syn QB Out']]}
    nba = pd.DataFrame([dict(team_id='5', player=f'Star {i}', position='G', status='Out', updated=now) for i in range(3)])
    stars = {f'star{i}': 25.0 for i in range(3)}
    assert tf.injury_adjustments('nba', nba, stars)['5'][0] == -4.0  # capped at two stars

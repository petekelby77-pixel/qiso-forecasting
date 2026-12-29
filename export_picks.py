"""Flatten the newest daily QISO report into a readable picks CSV and Notion 'QISO Runs' rows.

Writes (nothing is sent anywhere):
  reports/daily/picks/picks-<as_of>.csv            one row per pregame fixture
  reports/daily/picks/notion_qiso_runs-<as_of>.csv columns match the Notion QISO Runs data source
Model probabilities only. Market Probability / Kalshi Ticker stay blank unless a reviewed
contract quote exists in the report (config/contracts.json) - no market numbers are invented.
"""
import argparse, json, sqlite3
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from prospective_recorder import latest_report, ROOT
from challenger.settlement_bridge import SPORTS
from qiso.split_detector import (
    SplitConfig, best_split_by_event, detect_splits, quotes_from_kalshi_asks_csv, split_weight_multiplier,
)
from qiso.edge_gate import EdgeGateConfig, evaluate_pick_gate
from qiso.soccer_policy import load_soccer_policy, sport_status
from qiso.bankroll_manager import BankrollManager

PT = ZoneInfo('America/Los_Angeles')
LIVE = ROOT / 'data/live'
# Points of model-vs-market total difference treated as a clear (not just lean) over/under call.
OU_CLEAR = {'nfl': 3.0, 'cfb': 4.0, 'nba': 5.0, 'cbb': 5.0, 'nhl': 0.5, 'soccer': 0.4}


def implied(odds):
    if odds is None or pd.isna(odds):
        return None
    odds = float(odds)
    return 100 / (odds + 100) if odds > 0 else -odds / (-odds + 100)


def no_vig(row, sides):
    raw = {s: implied(row.get(f'ml_{s}')) for s in sides}
    if any(v is None for v in raw.values()):
        return {}
    total = sum(raw.values())
    return {s: v / total for s, v in raw.items()}


def load_live(live=LIVE):
    market = {}
    path = Path(live) / 'market_latest.csv'
    if path.exists():
        for r in pd.read_csv(path, dtype={'event_id': str}).to_dict('records'):
            market[(r['sport'], r['event_id'])] = r
    injuries = {}
    for f in (Path(live) / 'injuries').glob('*.csv') if (Path(live) / 'injuries').exists() else []:
        d = pd.read_csv(f, dtype={'team_id': str})
        if d.empty:
            continue
        recent = pd.to_datetime(d.updated, utc=True, errors='coerce') > pd.Timestamp.now(tz='UTC') - pd.Timedelta(days=30)
        for r in d[recent & (d.out.astype(bool) | d.questionable.astype(bool))].to_dict('records'):
            injuries.setdefault((r['sport'], r['team_id']), []).append(r)
    status = {}
    path = Path(live) / 'live_status.json'
    if path.exists():
        for g in json.loads(path.read_text()).get('games', []):
            status[(g['sport'], g['event_id'])] = g
    return market, injuries, status


def injury_flags(sport, team_id, name, injuries):
    rows = injuries.get((sport, str(team_id)), [])
    outs = [r for r in rows if r['out']]
    key = [r for r in rows if r['key_position']]
    flags = [f"{name}: KEY {r['position']} {r['player']} {r['status']}" for r in key]
    if sport == 'nba':
        flags += [f"{name}: {r['player']} ({r['position']}) {r['status']}" for r in outs if not r['key_position']][:5]
    elif outs:
        flags.append(f"{name}: {len(outs)} players out/IR/doubtful")
    return flags, bool([r for r in key if r['out']])


def ou_call(sport, model_total, interval, line):
    """P(over) from a normal approximation of the model total (sd from its 80% interval)."""
    from math import erf, sqrt
    if line is None or pd.isna(line) or model_total is None:
        return None, None, 'no market total'
    try:
        lo, hi = interval
        sd = max((float(hi) - float(lo)) / 2.5631, 1e-6)
    except (TypeError, ValueError):
        sd = None
    p_over = None if sd is None else 0.5 * (1 - erf((float(line) - model_total) / (sd * sqrt(2))))
    diff = model_total - float(line)
    side = 'Over' if diff > 0 else 'Under' if diff < 0 else 'Pass'
    strength = 'clear' if abs(diff) >= OU_CLEAR.get(sport, 3) else 'lean'
    return p_over, round(diff, 2), f'{side} ({strength})' if side != 'Pass' else 'Pass'


def candidates(db):
    if not Path(db).exists():
        return {}
    con = sqlite3.connect(f'file:{Path(db).resolve()}?mode=ro', uri=True)
    try:
        return {(s, e): json.loads(p) for s, e, p in con.execute('SELECT sport,event,p FROM forecasts')}
    finally:
        con.close()


def load_totals(live=LIVE, models=ROOT / 'data/models/totals_v2.json'):
    cfg = json.loads(Path(models).read_text()) if Path(models).exists() else {'sports': {}, 'version': None}
    path = Path(live) / 'totals_v2.csv'
    v2 = {(x['sport'], str(x['event_id'])): x for x in pd.read_csv(path, dtype={'event_id': str}).to_dict('records')} if path.exists() else {}
    return cfg, v2


def export(report_path, out_dir, db, live=LIVE, models=ROOT / 'data/models/totals_v2.json'):
    r = json.loads(Path(report_path).read_text())
    cand = candidates(db)
    market, injuries, live_status = load_live(live)
    totals_cfg, totals_v2 = load_totals(live, models)
    soccer_pol = load_soccer_policy()
    split_cfg = SplitConfig()
    gate_cfg = EdgeGateConfig()
    bankroll_mgr = BankrollManager(log_path=None)
    # Reviewed-contract quotes from daily_qiso (config/contracts.json) take priority; otherwise the
    # informational Kalshi YES asks written by propose_kalshi_contracts.py for the same report date.
    quotes = {}
    asks = Path(out_dir) / f"kalshi_asks-{r['as_of']}.csv"
    if asks.exists():
        for a in pd.read_csv(asks, dtype={'event_id': str}).to_dict('records'):
            quotes[(a['sport'], a['event_id'], a['selection'])] = {
                'ask': a['yes_ask'], 'contract_id': a['ticker'], 'provider': 'kalshi',
                'observed_utc': a['observed_utc'], 'source': 'kalshi public ask (unreviewed mapping)'}
    for m in r.get('markets', []):
        if m.get('status') == 'quoted':
            quotes[(m.get('sport'), str(m.get('event_id')), m.get('selection'))] = dict(m, source='reviewed contract quote')
    kalshi_split_quotes = quotes_from_kalshi_asks_csv(asks) if asks.exists() else {}
    best_splits = best_split_by_event(detect_splits(market, kalshi_split_quotes, threshold_pts=split_cfg.threshold_pts))
    rows, notion = [], []
    run_id = Path(report_path).stem
    for f in r['forecasts']:
        if not f.get('pregame_verified'):
            continue
        probs = {'home': f['p_home'], 'draw': f['p_draw'], 'away': f['p_away']}
        side = max(probs, key=probs.get)
        team = {'home': f.get('home_name'), 'away': f.get('away_name'), 'draw': 'Draw'}[side]
        start = pd.Timestamp(f['start_utc']).tz_convert(PT)
        c = cand.get((SPORTS[f['sport']], str(f['event_id'])))
        event = f"{f.get('away_name')} @ {f.get('home_name')}"
        rows.append({
            'as_of': r['as_of'], 'sport': f['sport'], 'event_id': f['event_id'],
            'start_pt': start.strftime('%Y-%m-%d %H:%M %Z'), 'away': f.get('away_name'), 'home': f.get('home_name'),
            'pick': team, 'pick_prob': round(probs[side], 4),
            'p_home': round(f['p_home'], 4), 'p_draw': round(f['p_draw'], 4), 'p_away': round(f['p_away'], 4),
            'proj_home_score': f['home_score'], 'proj_away_score': f['away_score'],
            'proj_home_spread': f['home_spread'], 'proj_total': f['total'],
            'total_80pct_interval': f.get('total_80pct_interval'),
            'challenger_p_home': None if c is None else round(c[0], 4),
            'score_probability_conflict': f.get('score_probability_conflict'),
        })
        m = market.get((f['sport'], str(f['event_id'])), {})
        line = m.get('total')
        t2 = totals_v2.get((f['sport'], str(f['event_id'])))
        scfg = totals_cfg['sports'].get(f['sport'], {})
        use_v2 = bool(t2) and bool(scfg.get('use_v2'))
        # The small documented injury adjustment applies to whichever totals model is active.
        model_total = t2['v2_total'] if use_v2 else round(f['total'] + (t2['injury_total_adj'] if t2 else 0.0), 2)
        p_over, ou_diff, call = ou_call(f['sport'], model_total, f.get('total_80pct_interval'), line)
        if use_v2 and line is not None and not pd.isna(line):
            from qiso.totals_model import p_over as _p
            p_over = _p(model_total, float(line), float(t2['residual_sd']))
        tier = None
        tier_hist = ''
        if p_over is not None:
            from qiso.totals_model import tier as _tier
            tier = _tier(p_over)
            hist = (scfg.get('new_tiers') if use_v2 else scfg.get('old_tiers')) or {}
            h = hist.get(tier) or {}
            if h.get('n'):
                tier_hist = f"{h['hit_rate']:.0%} of {h['n']} test games"
        nv = no_vig(m, ('home', 'away', 'draw') if f['sport'] == 'soccer' else ('home', 'away')) if m else {}
        mkt_spread = m.get('spread_home')
        flags_h, key_h = injury_flags(f['sport'], f['home_team'], f.get('home_name'), injuries)
        flags_a, key_a = injury_flags(f['sport'], f['away_team'], f.get('away_name'), injuries)
        g = live_status.get((f['sport'], str(f['event_id'])), {})
        rows[-1].update(
            market_provider=m.get('provider', ''), market_observed_utc=m.get('observed_utc', ''),
            market_total=line, model_total=model_total, total_diff=ou_diff,
            model_total_v1=f['total'], model_total_v2=None if not t2 else t2['v2_total'],
            totals_model='v2' if use_v2 else 'v1', injury_total_adj=None if not t2 else t2['injury_total_adj'],
            injury_adj_reasons='' if not t2 else (t2['injury_adj_reasons'] if isinstance(t2['injury_adj_reasons'], str) else ''),
            ou_p_over=None if p_over is None else round(p_over, 4), over_under_pick=call,
            ou_tier=tier, ou_tier_backtest_hit=tier_hist,
            market_home_spread=mkt_spread, model_home_spread=f['home_spread'],
            ats_lean='' if mkt_spread is None or pd.isna(mkt_spread) else
                (f"{f.get('home_name')} {mkt_spread:+g}" if f['home_spread'] < mkt_spread else f"{f.get('away_name')} {-mkt_spread:+g}"),
            market_ml_home=m.get('ml_home'), market_ml_away=m.get('ml_away'),
            market_novig_pick=None if side not in nv else round(nv[side], 4),
            model_minus_novig=None if side not in nv else round(probs[side] - nv[side], 4),
            injury_flags=' | '.join(flags_a + flags_h), key_player_out=key_h or key_a,
            game_state=g.get('state', ''), game_detail=g.get('detail', ''),
            live_score='' if g.get('state') in (None, 'pre') else f"{g.get('away_score')}-{g.get('home_score')}")
        sp_rec = best_splits.get((f['sport'], str(f['event_id'])))
        sp_mult = split_weight_multiplier(sp_rec, split_cfg)
        side_odds = m.get('ml_home') if side == 'home' else (m.get('ml_away') if side == 'away' else None)
        gate_res = evaluate_pick_gate(f['sport'], probs[side], nv.get(side), side_odds, gate_cfg)
        sp_stat = sport_status(f['sport'], soccer_pol)
        pick_weight = 0.0 if sp_stat != 'active' else round(probs[side] * sp_mult * gate_res.weight_multiplier, 4)
        conf_lbl = 'High' if probs[side] >= 0.72 else ('Med' if probs[side] >= 0.60 else 'Low')
        b_dec = bankroll_mgr.size_bet(
            game=event, pick=team, model_prob=probs[side], market_prob=nv.get(side),
            odds=side_odds, confidence=conf_lbl, log=False,
        )
        rows[-1].update(
            sport_status=sp_stat,
            dk_kalshi_split_flagged=bool(sp_rec and sp_rec.flagged),
            dk_kalshi_max_gap_pts=None if not sp_rec else sp_rec.abs_gap_pts,
            dk_kalshi_split_market='' if not sp_rec else sp_rec.market_type,
            dk_kalshi_lean='' if not sp_rec else sp_rec.lean_direction,
            dk_kalshi_dk_pct=None if not sp_rec else sp_rec.dk_price_pct,
            dk_kalshi_kalshi_pct=None if not sp_rec else sp_rec.kalshi_price_pct,
            edge_gate_passed=gate_res.passed,
            edge_gate_reason=gate_res.reason,
            pick_weight=pick_weight,
            suggested_stake=0.0 if sp_stat != 'active' else b_dec.stake,
            bankroll_action='skip' if sp_stat != 'active' else b_dec.action,
            bankroll_reason='sport_quarantined' if sp_stat != 'active' else b_dec.reason,
        )
        q = quotes.get((f['sport'], str(f['event_id']), f'{side}_win'), {})
        mp = q.get('ask')
        rows[-1].update(market_ask_pick=mp, model_minus_market=None if mp is None or pd.isna(mp) else round(probs[side] - float(mp), 4),
                        market_source=q.get('source', ''), kalshi_ticker=q.get('contract_id', ''))
        notion.append({
            'Prediction': f"{f['sport'].upper()}: {team} ({event})", 'Event': event,
            'Predicted Outcome': f"{team} win" if side != 'draw' else 'Draw',
            'Market Probability': '' if mp is None or pd.isna(mp) else mp,
            'Model Probability': round(probs[side], 4),
            'Market Snapshot Time': q.get('observed_utc', ''), 'Run Time': r['generated_at_utc'],
            'Checkbox': '', 'Kalshi Ticker': q.get('contract_id', '') if q.get('provider') == 'kalshi' else '',
            'Model Version': 'QISO v11 score model (daily_qiso.py)', 'Run ID': run_id, 'URL': '',
            'Date': start.strftime('%Y-%m-%d'),
        })
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    picks = out / f"picks-{r['as_of']}.csv"; notion_path = out / f"notion_qiso_runs-{r['as_of']}.csv"
    df_out = pd.DataFrame(rows)
    from qiso.adjusted_edges import apply_frame as recompute_edges
    df_out = recompute_edges(df_out, picks_dir=out)
    from qiso.market_disagree import apply_frame
    df_out = apply_frame(df_out)
    from qiso.phase1_rules import apply_phase1_frame
    df_out = apply_phase1_frame(df_out)
    if not df_out.empty and 'pick_weight' in df_out.columns:
        df_out['pick_rank'] = df_out['pick_weight'].rank(ascending=False, method='min').astype(int)
        df_out = df_out.sort_values(['sport', 'start_pt'])
    df_out.to_csv(picks, index=False)
    pd.DataFrame(notion).to_csv(notion_path, index=False)
    return {'picks': str(picks), 'notion_rows': str(notion_path), 'count': len(rows)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reports', type=Path, default=ROOT / 'reports/daily')
    p.add_argument('--report', type=Path)
    p.add_argument('--db', type=Path, default=ROOT / 'data/ledger/prospective.db')
    a = p.parse_args()
    print(json.dumps(export(a.report or latest_report(a.reports), a.reports / 'picks', a.db), indent=2))


if __name__ == '__main__':
    main()

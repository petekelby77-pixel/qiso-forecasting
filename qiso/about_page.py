"""Public explanation of QISO's methodology."""
from __future__ import annotations

import html
import json
from pathlib import Path

from qiso import phase1_rules as p1
from qiso.daily_changes import PT

ROOT = Path(__file__).resolve().parents[1]


def e(v):
    return html.escape('' if v is None else str(v))


def render(root=ROOT):
    from qiso import tools_pages, market_disagree
    root = Path(root)
    rec = p1.record_overview(root).get('headline')
    if rec:
        record = (f'<p><strong>Current official record:</strong> <span class="qi-win">{rec["w"]:,} wins</span>, '
                  f'<span class="qi-loss">{rec["l"]:,} losses</span> ({rec["pct"]:.1f}%), '
                  f'{e(rec["first"])} to {e(rec["last"])}. <a href="/record">See the full record</a>.</p>')
    else:
        record = '<p>The official record is currently unavailable.</p>'
    clv = p1.clv_summary_stats(root)
    o = clv['overall']
    if o['n']:
        clv_live = (f'<p><strong>Recorded closing-line audit:</strong> beat the close {o["beat"]:,} times, '
                    f'matched it {o["match"]:,} times, and missed it {o["behind"]:,} times '
                    f'({o["beat_pct"]:.1f}% beat, out of {o["n"]:,}), '
                    f'{e(clv["date_min"])} to {e(clv["date_max"])}.</p>')
    else:
        clv_live = '<p>No closing-line audit results are available yet.</p>'

    benched = p1.benched_segments(root)
    if benched:
        bench = '<ul>' + ''.join(f'<li>{e(v["label"])}</li>' for _, v in sorted(benched.items())) + '</ul>'
    else:
        bench = '<p>No categories are currently benched.</p>'

    weights = ''
    for cfg_path in (root / 'tuning_v2/config/tuning_v2.json',):
        try:
            cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
            vals = cfg.get('shrink_w_logit') or {}
            if cfg.get('enabled') and vals:
                rows = ''.join(f'<tr><td>{e(str(k).upper())}</td><td>{float(v):.0%}</td><td>{1-float(v):.0%}</td></tr>'
                               for k, v in vals.items())
                weights = ('<table><thead><tr><th>Sport</th><th>QISO weight</th><th>Market weight</th></tr></thead>'
                           f'<tbody>{rows}</tbody></table>')
            elif not cfg.get('enabled'):
                weights = '<p>The market blend is currently turned off, so the headline uses the unblended model.</p>'
        except (OSError, ValueError, TypeError):
            pass

    body = f"""<div id="qiso-about">
<h1>About QISO</h1>
<p class="qi-disclaimer"><strong>Research and tracking only, not betting advice.</strong> QISO provides probabilities, and any prediction can be wrong.</p>

<section><h2>What QISO predicts</h2>
<p>QISO forecasts team games in the NFL, NBA, college football, college basketball, NHL, and soccer. For each game it estimates the winner and win probability, and projects scores, the point spread, and the total combined score. It does not currently produce player-prop predictions. The site also has a separate crypto tracking page.</p></section>

<section><h2>How the model works</h2>
<p>The base model learns from earlier completed games. It uses Elo-style team ratings, including home advantage, each team's recent scoring and results over its last five games, and days of rest. A statistical model projects each team's score. Past prediction errors are used to turn those projections into win probabilities, including the possibility of a draw.</p>
<h3>Market blend (v2)</h3>
<p>The headline pick is usually the v2 pick. It moves QISO's estimate toward the market's probability after removing the bookmaker's margin. The weights below are applied on a log-odds scale. When a key player is marked out, v2 gives the model weight zero and uses the market probability as the starting point for that blend. If there is no market line, or the sport has no blend weight, v2 uses the model's own probability. The card also shows the separate QISO estimate.</p>
{weights}
<h3>Injuries and quarterbacks</h3>
<p>Injury adjustments use confirmed absences from available injury feeds, such as players who are out, on injured reserve, or suspended. Doubtful players also count in the NFL and college football. Each absence changes the projected spread by a position-based amount, with smaller effects for additional absences and a cap for each sport. The win-probability change is deliberately reduced and capped at {15} percentage points.</p>
<p>The projected total also drops by 3 points for a college football team with a quarterback out and by 1.5 points for an NFL team. In the NBA, when a key player is out, the total drops by 1 point for each team with an absence. Quarterback and other starting-player absences can also be included in the earlier totals forecast.</p>
<p>ESPN does not publish league injury feeds for college basketball or soccer. If college football's ESPN feed is stale, QISO can use a current college availability tracker. Otherwise, missing injury data is marked unavailable rather than guessed. Edges are calculated from the injury-adjusted probability.</p></section>

<section><h2>Filters and warnings</h2>
<h3>+{p1.MIN_EDGE_PTS:g}-point edge filter</h3>
<p>Edge is QISO's injury-adjusted win probability minus the market probability without the bookmaker's margin. A pick passes when that difference is at least {p1.MIN_EDGE_PTS:g} percentage points, the market-disagreement warning is off, and its category is not benched. A separate saved weighting rule also avoids boosting heavy favorites at odds of −400 or more extreme.</p>
<h3>Proven-only totals</h3>
<p>An over or under is shown as a play only when its totals tier hit at least {p1.PROVEN_TOTAL_MIN_HIT:g}% in backtesting, roughly the break-even rate at −110 odds. Otherwise the total is marked as no play.</p>
<h3>Benched categories</h3>
<p>A sport and market category is benched when it has at least {p1.BENCH_MIN_PICKS} graded picks and has won less than {p1.BENCH_MIN_PCT:g}% of them. Benched picks are still recorded but are not treated as edges.</p>
<p><strong>Currently benched:</strong></p>{bench}
<h3>Market-disagreement flag</h3>
<p>A game is flagged when QISO's win probability differs from the market by more than {market_disagree.PROB_LIMIT*100:g} percentage points, or its projected spread differs by more than {market_disagree.SPREAD_LIMIT:g} points. The pick remains visible, but it does not pass the edge filter.</p>
<h3>Edge-move alerts</h3>
<p>QISO saves each pick's edge when it is first posted for the day. If a later refresh or pre-game check finds that the edge has moved by more than 2 percentage points in either direction, the pick card shows an alert.</p></section>

<section><h2>Closing-line value (CLV)</h2>
<p>Closing-line value compares the market when a pick was recorded with the latest market before the game started. QISO saves snapshots during refreshes and pre-game checks. If the market moves toward QISO's pick, the pick beat the closing line. This is separate from whether the pick won the game.</p>
{clv_live}</section>

<section><h2>Official record</h2>
<p>The official record counts straight-up winner picks stored in an append-only ledger before the game starts. These forecasts come from a fixed, frozen version of QISO's forecasting models, chosen for pre-game testing, using only completed games from earlier dates. Only verified pre-game forecasts are eligible, and the first recorded forecast for a game is kept. The frozen forecast can differ from a later headline pick on the daily board.</p>
<p>After the game, the forecast is graded against the final ESPN score. There is one entry per game; if a soccer team is picked and the game ends in a draw, that counts as a loss. Games that cannot be matched or have not finished remain ungraded. The official record does not combine spreads, totals, other tracking logs, or personal Human Intuition entries. Those are shown separately on the <a href="/history">history page</a>.</p>
{record}</section>
<p class="qi-disclaimer"><strong>Research and tracking only, not betting advice.</strong></p>
</div>"""
    css = """<style>
#qiso-about{max-width:850px;margin:auto;overflow-wrap:anywhere}
#qiso-about section{background:linear-gradient(135deg,rgba(12,13,15,.96),rgba(24,25,28,.96));border:1px solid rgba(212,175,55,.28);border-radius:12px;padding:16px;margin:14px 0}
#qiso-about h2{margin-top:0;color:#f0d78c;font-size:1.25rem}#qiso-about h3{font-size:1.02rem;color:#e5e7eb}
#qiso-about a{color:#7dd3fc}#qiso-about .qi-win{color:#4ade80}#qiso-about .qi-loss{color:#f87171}
#qiso-about .qi-disclaimer{padding:12px 14px;border:1px solid #c9a95b;border-radius:10px;background:#1b1912}
#qiso-about table{width:100%;border-collapse:collapse;font-size:.9rem}#qiso-about th,#qiso-about td{padding:7px;border-bottom:1px solid #333;text-align:left}
</style>"""
    return tools_pages._shell('About', '/about', body, extra_css=css)

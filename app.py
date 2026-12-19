"""One-command QISO offline research dashboard; no live market claims."""
import argparse, json, html
from pathlib import Path
import pandas as pd
from qiso.data import load_games
from qiso.metrics import score, calibration
from qiso.audit import audit
from predict import run

def generate(input_csv, output_dir, min_train=30, *, predictions=None):
    if predictions is None:
        df = load_games(input_csv)
        if df.empty:
            raise ValueError('No completed games in input')
        predictions = run(df, min_train=min_train)
    out=Path(output_dir);out.mkdir(parents=True,exist_ok=True)
    pred = predictions
    pred.to_csv(out/'predictions.csv',index=False)
    hold=audit(pred)
    hold.to_csv(out/'holdout_metrics.csv',index=False)
    records=[]
    for sport,g in pred.groupby('sport'):
        for name,col in [('Elo','p_elo'),('Logistic','p_logistic'),('Blend','p_blend')]:
            m=score(g.home_win,g[col]); records.append({'sport':sport,'model':name,**m})
    (out/'full_sample_metrics.json').write_text(json.dumps(records,indent=2))
    source=html.escape(str(input_csv))
    cards=''.join(f'<article><div class="eyebrow">{html.escape(r["sport"].upper())} · {html.escape(r["model"])}</div><strong>{r["accuracy"]*100:.1f}%</strong><span>Accuracy · {r["n"]} games</span><small>Brier {r["brier"]:.4f} · Log loss {r["log_loss"]:.4f}</small></article>' for r in records)
    table=''.join(f'<tr><td>{html.escape(str(r["sport"]))}</td><td>{html.escape(str(r["model"]))}</td><td>{int(r["n_test"])}</td><td>{float(r["accuracy"])*100:.1f}%</td><td>{float(r["brier"]):.4f}</td><td>{float(r["log_loss"]):.4f}</td></tr>' for _,r in hold.iterrows())
    recent=pred.sort_values('date').tail(15).iloc[::-1]
    rows=''.join(f'<tr><td>{pd.Timestamp(r["date"]).date()}</td><td>{html.escape(str(r["away_team"]))} @ {html.escape(str(r["home_team"]))}</td><td>{int(r["away_score"])}–{int(r["home_score"])}</td><td>{float(r["p_blend"])*100:.1f}%</td><td>{html.escape(str(r["model_status"]))}</td></tr>' for _,r in recent.iterrows())
    is_excerpt='nfl_1999_real_excerpt' in str(input_csv)
    provenance=('Historical NFL excerpt manually transcribed from public archive; transcription not independently reverified.' if is_excerpt else 'Source provenance must be independently checked. Synthetic data must never be treated as historical.')
    page="""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>QISO Research Dashboard</title><style>
    :root{color-scheme:dark;font-family:Inter,system-ui,-apple-system,sans-serif}body{margin:0;background:#0b1220;color:#e5edf8}main{max-width:1150px;margin:auto;padding:38px 24px}header{display:flex;justify-content:space-between;gap:20px;align-items:center}h1{font-size:38px;margin:12px 0}h2{margin-top:40px;font-size:21px}.sub,.note{color:#9fb1c8}.pill{background:#193348;border:1px solid #31576c;border-radius:30px;padding:8px 12px;color:#80dfc1;font-size:12px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px;margin-top:22px}article{border:1px solid #2b3b50;border-radius:16px;padding:20px;background:#152236;display:flex;flex-direction:column;gap:9px}article strong{font-size:34px}article span,article small{color:#9fb1c8}.eyebrow{font-size:12px;text-transform:uppercase;color:#7dd9c2;letter-spacing:1px}.table{overflow:auto;border:1px solid #2b3b50;border-radius:14px}table{width:100%;border-collapse:collapse;white-space:nowrap}th,td{padding:13px 15px;text-align:left;border-bottom:1px solid #26364a}th{color:#9fb1c8;font-size:12px;text-transform:uppercase}tr:last-child td{border-bottom:0}.warn{border-left:3px solid #f3bc6a;background:#272a32;padding:16px;border-radius:8px;margin-top:22px}a{color:#7dd9c2}footer{color:#8295ad;margin:40px 0 10px;font-size:13px}@media(max-width:600px){h1{font-size:28px}header{display:block}}
    </style></head><body><main><header><div class="eyebrow">QISO · Offline research application</div><div class="pill">COMPLETED GAMES · NOT LIVE</div></header><h1>Sports prediction research</h1><p class="sub">Historical walk-forward evaluation · dataset: <code>__SOURCE__</code> · __COUNT__ games</p><div class="warn"><b>Research only.</b> __PROVENANCE__ No verified profitability, live odds, injury integration, or quantum advantage. Scores below are historical evaluations, not future-game picks.</div><h2>Full-sample prequential scores</h2><div class="grid">__CARDS__</div><h2>Final 25% chronological holdout</h2><p class="note">Predictions are generated using preceding games; holdout is not an independently collected prospective test. Cold-start predictions may be included.</p><div class="table"><table><thead><tr><th>Sport</th><th>Model</th><th>Games</th><th>Accuracy</th><th>Brier ↓</th><th>Log loss ↓</th></tr></thead><tbody>__HOLD__</tbody></table></div><h2>Most recent historical games</h2><div class="table"><table><thead><tr><th>Date</th><th>Matchup</th><th>Final score</th><th>Predicted home win</th><th>Model status</th></tr></thead><tbody>__ROWS__</tbody></table></div><footer>Generated locally by QISO. CSV predictions, holdout metrics, and JSON metrics are available in the same output folder.</footer></main></body></html>"""
    for k,v in {'__SOURCE__':source,'__COUNT__':str(len(pred)),'__PROVENANCE__':html.escape(provenance),'__CARDS__':cards,'__HOLD__':table,'__ROWS__':rows}.items():page=page.replace(k,v)
    (out/'dashboard.html').write_text(page,encoding='utf-8')
    return out

if __name__=='__main__':
    p=argparse.ArgumentParser(description='QISO historical research dashboard')
    p.add_argument('--input',default='data/nfl_1999_real_excerpt.csv')
    p.add_argument('--output',default='reports/historical_nfl')
    p.add_argument('--min-train',type=int,default=30)
    args=p.parse_args()
    print('Created',generate(args.input,args.output,args.min_train)/'dashboard.html')

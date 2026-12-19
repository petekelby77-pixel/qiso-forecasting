import argparse
from qiso.data import load_games
from qiso.audit import audit
from predict import run
p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--output',required=True);p.add_argument('--min-train',type=int,default=60);a=p.parse_args()
r=audit(run(load_games(a.input),a.min_train))
r.to_csv(a.output,index=False)
print(r.to_string(index=False))

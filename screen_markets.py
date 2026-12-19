import argparse
import pandas as pd
from qiso.market import screen
p=argparse.ArgumentParser()
p.add_argument('--input',required=True);p.add_argument('--output',required=True)
p.add_argument('--min-edge',type=float,default=.05);p.add_argument('--min-ev',type=float,default=.02)
a=p.parse_args()
r=screen(pd.read_csv(a.input),a.min_edge,a.min_ev)
r.to_csv(a.output,index=False)
print(f'Screened {len(r)} markets; {int(r.research_flag.sum())} unvalidated research flags. Output: {a.output}')

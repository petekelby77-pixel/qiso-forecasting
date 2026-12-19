import argparse
from qiso.data import load_games
from predict import run
from qiso.metrics import score

def main():
 p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--min-train',type=int,default=60);a=p.parse_args();pred=run(load_games(a.input),a.min_train)
 for sport,g in pred.groupby('sport'):
  print('\n',sport,'n=',len(g))
  for col in ['p_elo','p_logistic','p_blend']:
   print(col,score(g.home_win,g[col]))
 print('\nOVERALL')
 for col in ['p_elo','p_logistic','p_blend']:
  print(col,score(pred.home_win,pred[col]))
if __name__=='__main__':main()

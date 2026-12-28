"""2026-12-26 weekly run (executed 12/28). The 12/19 run stopped before its ideas were evaluated; this runs its idea list
(exp_1219.IDEAS: 9 new ideas + e7 combination + d1 / c1 re-checks) with bars to 12/24. Uses fast_eval (same verdict logic).
Output: research/data/exp_1226.txt"""
import sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, 'research')
from multiprocessing import Pool
import fast_eval
import shipbar
from exp_1219 import IDEAS
from shipbar import LIVE_PARAMS as T
from harness import *

shipbar.END = '2026-12-26'
shipbar.OOS = ('2023-03-01', shipbar.END)
shipbar.WINS = WINDOWS[:-1] + [(WINDOWS[-1][0], shipbar.END)]

if __name__ == '__main__':
    print('END', shipbar.END)
    for u in ('full', 'static'):
        print('LIVE', u, fmt(simulate(universe(u), T, shipbar.START, shipbar.END)), flush=True)
    with Pool(fast_eval.WORKERS) as pool:
        for ok, line in fast_eval.run_all(IDEAS, T, pool).values():
            print(line, flush=True)

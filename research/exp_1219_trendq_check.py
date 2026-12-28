"""2026-12-19: 4-week rollback re-check of 1fd12930 (trendq ranking) under big-bet: LIVE vs the momentum-ranked revert target,
full period / static / 4 windows / jackknife, END 12/19. Output: research/data/exp_1219_trendq_check.txt"""
import sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, 'research')
import shipbar
from shipbar import LIVE_PARAMS as T, evaluate
from harness import *
shipbar.END = '2026-12-19'
shipbar.OOS = ('2023-03-01', shipbar.END)
shipbar.WINS = WINDOWS[:-1] + [(WINDOWS[-1][0], shipbar.END)]
if __name__ == '__main__':
    M = replace(T, score_mode='mom')
    print(evaluate('momentum (revert target)', [('', M)], 0, live=T)[1])

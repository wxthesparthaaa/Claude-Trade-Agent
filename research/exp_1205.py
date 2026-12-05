"""2026-12-05 weekly run: 8 new ideas through the ship bar against the CURRENT live config (big-bet: no core, 2 satellites
at 50%, no momentum exit, no drawdown halt), END 2026-12-05. New harness features (off by default): score_mode 'tq_accel' /
'martin', fip_min, max_ret_skip, cap_set, riskoff_beta. Output: research/data/exp_1205.txt"""
import os, sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, 'research')
from multiprocessing import Pool
import shipbar
from shipbar import LIVE_PARAMS as T, evaluate
from harness import *

shipbar.END = '2026-12-05'
shipbar.OOS = ('2023-03-01', shipbar.END)
shipbar.WINS = WINDOWS[:-1] + [(WINDOWS[-1][0], shipbar.END)]
r = replace
COMMOD = ('CPER', 'DBC', 'GLD', 'SLV', 'UNG', 'USO')
IDEAS = {
    'a1_tq_accel': ([('', r(T, score_mode='tq_accel', accel_w=w)) for w in (0.4, 0.5, 0.6)], 1),
    'a2_martin_rank': ([('', r(T, score_mode='martin', trend_win=w)) for w in (101, 126, 151)], 1),
    'a3_frog_in_pan': ([('', r(T, fip_min=x)) for x in (0.04, 0.05, 0.06)], 1),
    'a4_max_ret_skip': ([('', r(T, max_ret_skip=x)) for x in (0.08, 0.10, 0.12)], 1),
    'a5_commod_cap1': ([('', r(T, cap_set=(('USO', 'UNG', 'DBC'), 1))), ('', r(T, cap_set=(COMMOD, 1)))], 1),
    'a6_weekly_scan': ([('', r(T, cadence=c)) for c in (4, 5, 6)], 1),
    'a7_riskoff_beta': ([('', r(T, riskoff_beta=b)) for b in (0.8, 1.0, 1.2)], 1),
    'a8_min_3y_history': ([('', r(T, min_bars=b)) for b in (605, 756, 907)], 1),
}


def run(name):
    grid, center = IDEAS[name]
    return evaluate(name, grid, center, live=T)


if __name__ == '__main__':
    F, S = universe('full'), universe('static')
    print('LIVE full', fmt(simulate(F, T, shipbar.START, shipbar.END)))
    print('LIVE static', fmt(simulate(S, T, shipbar.START, shipbar.END)), flush=True)
    with Pool(min(len(IDEAS), max(os.cpu_count() - 1, 1))) as pool:
        for ok, line in pool.imap(run, list(IDEAS)):
            print(line, flush=True)

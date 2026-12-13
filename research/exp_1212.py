"""2026-12-12 weekly run (executed 12/13): 10 new ideas through the ship bar against the CURRENT live config (big-bet: no core,
2 satellites at 50%, no momentum exit, no drawdown halt), END 2026-12-12. New harness features (off by default):
held_conf_min, r2_pow, earn_trim, decay_exit, fast_dd, score_mode 'tq_rel'. Output: research/data/exp_1212.txt"""
import os, sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, 'research')
from multiprocessing import Pool
import shipbar
from shipbar import LIVE_PARAMS as T, evaluate
from harness import *

shipbar.END = '2026-12-12'
shipbar.OOS = ('2023-03-01', shipbar.END)
shipbar.WINS = WINDOWS[:-1] + [(WINDOWS[-1][0], shipbar.END)]
r = replace
IDEAS = {
    'd1_held_conf_min': ([('', r(T, held_conf_min=x)) for x in (40.0, 50.0, 60.0)], 1),
    'd2_conf_gate_65': ([('', r(T, conf_thresh=x)) for x in (62.0, 65.0, 68.0)], 1),
    'd3_gate_on_trendq': ([('', r(T, gate_tq=x)) for x in (0.0, 0.05, 0.10)], 1),
    'd4_r2_pow_half': ([('', r(T, r2_pow=x)) for x in (0.4, 0.5, 0.6)], 1),
    'd5_tilt_w_0.2': ([('', r(T, sector_tilt_w=x)) for x in (0.16, 0.20, 0.24)], 1),
    'd6_earn_trim': ([('', r(T, earn_trim=x)) for x in (1, 2)], 0),
    'd7_decay_exit': ([('', r(T, decay_exit=x)) for x in (0.4, 0.5, 0.6)], 1),
    'd8_trend_win_100': ([('', r(T, trend_win=x)) for x in (80, 100, 120)], 1),
    'd9_fast_dd': ([('', r(T, fast_dd=x)) for x in (0.08, 0.10, 0.12)], 1),
    'd10_tq_rel_spy': ([('', r(T, score_mode='tq_rel', trend_win=x)) for x in (101, 126, 151)], 1),
    'c1_xle_recheck': ([('+xle', r(T, sat_exclude=('USO', 'UNG')))], 0),
}


def run(name):
    grid, center = IDEAS[name]
    return evaluate(name, grid, center, live=T)


if __name__ == '__main__':
    F, S = universe('full'), universe('static')
    print('END', shipbar.END)
    print('LIVE full', fmt(simulate(F, T, shipbar.START, shipbar.END)))
    print('LIVE static', fmt(simulate(S, T, shipbar.START, shipbar.END)), flush=True)
    names = sys.argv[1:] or list(IDEAS)
    with Pool(min(len(names), max(os.cpu_count() - 1, 1))) as pool:
        for ok, line in pool.imap(run, names):
            print(line, flush=True)

"""2026-12-05 weekly run, round 2: 7 more ideas through the ship bar vs CURRENT LIVE (big-bet), END 2026-12-05.
New harness features (off by default): score_mode 'tq_skip' / 'tq_fip', fip_win, vol_target, universe suffix '+energyeq'.
Output: research/data/exp_1205b.txt"""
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
IDEAS = {
    'b1_trendq_skip_month': ([('', r(T, score_mode='tq_skip', tq_skip=k)) for k in (17, 21, 25)], 1),
    'b2_trendq_x_fip': ([('', r(T, score_mode='tq_fip', fip_w=w)) for w in (4.0, 5.0, 6.0)], 1),
    'b3_fip_gate_63d': ([('', r(T, fip_min=x, fip_win=63)) for x in (0.04, 0.05, 0.06)], 1),
    'b4_sector_etf_sats': ([('+etf', T)], 0),
    'b5_xle_xlb_for_uso_ung': ([('+energyeq', r(T, sat_exclude=('USO', 'UNG')))], 0),
    'b6_broad_2020_caps': ([('+broad', T)], 0),
    'b7_vol_managed_sats': ([('', r(T, vol_target=v)) for v in (0.16, 0.20, 0.24)], 1),
}


def run(name):
    grid, center = IDEAS[name]
    return evaluate(name, grid, center, live=T)


if __name__ == '__main__':
    with Pool(min(len(IDEAS), max(os.cpu_count() - 1, 1))) as pool:
        for ok, line in pool.imap(run, list(IDEAS)):
            print(line, flush=True)

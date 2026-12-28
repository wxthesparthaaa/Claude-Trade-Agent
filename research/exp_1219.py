"""2026-12-19 weekly run (executed 12/20): new ideas through the ship bar against the CURRENT live config (big-bet: no core,
2 satellites at 50%, no momentum exit, no drawdown halt), END 2026-12-19. New harness features (off by default):
swap_confirm, rot_days, abs_mom_gate, tq_score_w / score_mode 'tq_plus', riskoff_win, score_mode 'tq_mom_rank'.
Output: research/data/exp_1219.txt (LIVE lines only: the run stopped there; the ideas were evaluated by exp_1226.py)"""
import os, sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, 'research')
from multiprocessing import Pool
import shipbar
from shipbar import LIVE_PARAMS as T, evaluate
from harness import *

shipbar.END = '2026-12-19'
shipbar.OOS = ('2023-03-01', shipbar.END)
shipbar.WINS = WINDOWS[:-1] + [(WINDOWS[-1][0], shipbar.END)]
r = replace
IDEAS = {
    'e1_swap_confirm_2': ([('', r(T, swap_confirm=x)) for x in (1, 2, 3)], 1),
    'e2_rotate_mondays': ([('', r(T, rot_days='mon'))], 0),
    'e11_rotate_turn_of_month': ([('', r(T, rot_days='tom'))], 0),
    'e3_tq_mom_rank': ([('', r(T, score_mode='tq_mom_rank', trend_win=x)) for x in (101, 126, 151)], 1),
    'e4_abs_mom_252': ([('', r(T, abs_mom_gate=x)) for x in (202, 252, 302)], 1),
    'e5_tq_plus_score': ([('', r(T, score_mode='tq_plus', tq_score_w=x)) for x in (0.24, 0.3, 0.36)], 1),
    'e6_riskoff_win_252': ([('', r(T, riskoff_win=x)) for x in (202, 252, 302)], 1),
    'e8_cash_10pct': ([('', r(T, sat_pct=x, max_single=x / 2)) for x in (0.88, 0.9, 0.92)], 1),
    'e7_d1_plus_c1': ([('+xle', r(T, held_conf_min=x, sat_exclude=('USO', 'UNG'))) for x in (44.0, 55.0, 66.0)], 1),
    'd1_recheck_55': ([('', r(T, held_conf_min=x)) for x in (44.0, 55.0, 66.0)], 1),
    'c1_recheck': ([('+xle', r(T, sat_exclude=('USO', 'UNG')))], 0),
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

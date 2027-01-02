"""2027-01-02 weekly run: 10 new ideas + c1 re-check (with the jackknife fix) through the ship bar vs LIVE big-bet, END 2027-01-02,
and the same settings on the point-in-time RULE list (backlog #80; data to 2026-12-24). Two pools of half the cores side by side.
Usage: python research/exp_0102.py bar | rule.   Output: research/data/exp_0102_bar.txt, exp_0102_rule.txt"""
import random, sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, 'research')
import fast_eval   # first: one thread per worker
from multiprocessing import Pool
import shipbar
from shipbar import LIVE_PARAMS as T
from harness import *

shipbar.END = '2027-01-02'
shipbar.OOS = ('2023-03-01', shipbar.END)
shipbar.WINS = WINDOWS[:-1] + [(WINDOWS[-1][0], shipbar.END)]
r = replace
X = ('USO', 'UNG')
W = (101, 126, 151)
IDEAS = {
    'g1_winsor_2sd': ([('', r(T, score_mode='tq_wins', wins_k=x)) for x in (1.6, 2.0, 2.4)], 1),
    'g2_overnight_trend': ([('', r(T, score_mode='tq_on', trend_win=x)) for x in W], 1),
    'g3_exp_weight_hl63': ([('', r(T, score_mode='tq_ew', ew_hl=x)) for x in (50, 63, 76)], 1),
    'g4_volume_weighted': ([('', r(T, score_mode='tq_vw', trend_win=x)) for x in W], 1),
    'g5_window_ensemble': ([('', r(T, score_mode='tq_ens', trend_win=x)) for x in W], 1),
    'g6_near_52w_high_x': ([('', r(T, score_mode='tq_hi', hi_pow=x)) for x in (1.6, 2.0, 2.4)], 1),
    'g7_seasonality': ([('', r(T, score_mode='tq_seas', seas_w=x)) for x in (0.8, 1.0, 1.2)], 1),
    'g8_downside_risk': ([('', r(T, score_mode='tq_down', trend_win=x)) for x in W], 1),
    'g9_group_tilt': ([('', r(T, tilt_grp=True, sector_tilt_w=x)) for x in (0.08, 0.1, 0.12)], 1),
    'g10_invvol_two_bets': ([('', r(T, sat_weight_scheme='invvol'))], 0),
    'g11_add_xle_keep_uso': ([('+xle', T)], 0),
    'g12_add_xle_no_ung': ([('+xle', r(T, sat_exclude=('UNG',)))], 0),
    'c1_recheck': ([('+xle', r(T, sat_exclude=X))], 0),
}


def rule_job(a):
    import exp_1225_universe as U
    n, name, start, end, seed_i = a
    keep = None
    if seed_i is not None:
        every = sorted(U.dollar_volume().columns)
        keep = set(random.Random(100 + seed_i).sample(every, int(len(every) * 0.7)))
    u, _, mem = U.build(('rule', n), 'full', keep)
    sfx, p = IDEAS[name][0][IDEAS[name][1]] if name != 'LIVE' else ('', T)
    etfs = {'USO', 'XLE'} if name == '+USO+XLE' else {'XLE'} if 'xle' in sfx else set()
    base_mem = mem
    if etfs:                       # rule names + the ETF as a permanent candidate (backlog #81)
        u = {**u, **{s: 'satellite' for s in etfs}}

        def mem(syms, idx):
            m = base_mem(syms, idx)
            for s in etfs:
                m[:, syms.index(s)] = True
            return m
    U.H.MEMBERS_FN = mem
    U.H._GROUPS = None if p.tilt_grp else U.semi_groups(u)
    res = U.H.simulate(u, U.H.Params(**p.__dict__), start, end)
    return res['ret'], res['mdd'], res['orders']


if __name__ == '__main__':
    with Pool(max(fast_eval.WORKERS // 2, 1)) as pool:
        if sys.argv[1] == 'bar':
            print('END', shipbar.END)
            for u in ('full', 'static'):
                print('LIVE', u, fmt(simulate(universe(u), T, shipbar.START, shipbar.END)), flush=True)
            for ok, line in fast_eval.run_all(IDEAS, T, pool).values():
                print(line, flush=True)
        else:
            import exp_1225_universe as U
            names = ['LIVE'] + [k for k in IDEAS if k not in ('g12_add_xle_no_ung', 'c1_recheck', 'g9_group_tilt')]
            J = [(n, k, U.START, U.END, None) for n in (20, 30, 50) for k in names]
            J += [(30, k, a, b, None) for a, b in U.WINS for k in names]
            J += [(30, k, U.START, U.END, i) for i in range(20) for k in names]
            R = dict(zip(J, pool.imap(rule_job, J, chunksize=2)))
            for k in names:
                full = ' '.join(f"top{n} {R[n, k, U.START, U.END, None][0]*100:6.0f}% ({R[n, k, U.START, U.END, None][1]*100:.0f})" for n in (20, 30, 50))
                wd = [round(100 * (R[30, k, a, b, None][0] - R[30, 'LIVE', a, b, None][0])) for a, b in U.WINS]
                jk = sum(bool(R[30, k, U.START, U.END, i][0] > R[30, 'LIVE', U.START, U.END, i][0]) for i in range(20))
                print(f"{k:22s} {full} | windows vs LIVE {wd} | jack {jk}/20 | orders {R[30, k, U.START, U.END, None][2]}", flush=True)

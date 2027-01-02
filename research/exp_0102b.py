"""2027-01-02: c1's question (XLE instead of USO/UNG) where it has not been asked before.
  A. on the point-in-time RULE list (least hindsight): rule names + USO + UNG (today's commodity exposure) vs rule names + XLE, vs neither;
  B. 4 more jackknife seeds on our own list, now that the jackknife really includes XLE, for c1 and for 'no USO/UNG' alone;
  C. walk-forward gap: in-sample by calendar year, c1 minus LIVE, 5 start capitals (is the 2020-23 loss one event?).
Output: research/data/exp_0102b.txt"""
import random, sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, 'research')
import fast_eval
from multiprocessing import Pool
from shipbar import LIVE_PARAMS as T, jack_pairs
from harness import *
END, S0 = '2027-01-02', '2020-03-01'
C1 = replace(T, sat_exclude=('USO', 'UNG'))
ETF = {'none': (), 'USO+UNG': ('USO', 'UNG'), 'XLE': ('XLE',)}


def rule_job(a):
    import exp_1225_universe as U
    n, kind, start, end, seed = a
    keep = None
    if seed is not None:
        every = sorted(U.dollar_volume().columns)
        keep = set(random.Random(100 + seed).sample(every, int(len(every) * 0.7)))
    u, p, mem = U.build(('rule', n), 'full', keep)
    u = {**u, **{s: 'satellite' for s in ETF[kind]}}

    def fn(syms, idx):
        m = mem(syms, idx)
        for s in ETF[kind]:
            m[:, syms.index(s)] = True
        return m
    U.H.MEMBERS_FN, U.H._GROUPS = fn, U.semi_groups(u)
    r = U.H.simulate(u, p, start, end)
    return r['ret'], r['mdd']


def job(a):
    if a[0] == 'rule':
        return rule_job(a[1:])
    _, u, p, s, e = a
    r = simulate(u, p, s, e)
    return r['ret'], r['mdd']


if __name__ == '__main__':
    import exp_1225_universe as U
    J = {}
    for k in ETF:
        for n in (20, 30, 50):
            J['r', n, k] = ('rule', n, k, U.START, U.END, None)
            for i, (a, b) in enumerate(U.WINS):
                J['rw', n, k, i] = ('rule', n, k, a, b, None)
        for i in range(20):
            J['rj', k, i] = ('rule', 30, k, U.START, U.END, i)
    for seed in (11, 13, 17, 19):
        for i, (b, c) in enumerate(jack_pairs('+xle', seed=seed)):
            J['j', 'LIVE', seed, i], J['j', 'c1', seed, i], J['j', 'no', seed, i] = ('b', b, T, S0, END), ('b', c, C1, S0, END), ('b', b, C1, S0, END)
    F, FX = universe('full'), universe('full+xle')
    YR = [('2020-03-01', '2021-01-01')] + [(f'{y}-01-01', f'{y+1}-01-01') for y in range(2021, 2027)]
    CAPS = (4000, 4500, 5000, 5500, 6000)
    for y, (a, b) in enumerate(YR):
        for c in CAPS:
            J['y', 'LIVE', y, c], J['y', 'c1', y, c] = ('b', F, replace(T, capital=c), a, b), ('b', FX, replace(C1, capital=c), a, b)
    order = sorted(J, key=lambda k: str(J[k][0]), reverse=True)   # heavy rule-list jobs first
    with Pool(fast_eval.WORKERS) as pool:
        R = dict(zip(order, pool.imap(job, [J[k] for k in order], chunksize=1)))
    for n in (20, 30, 50):
        print(f"rule top {n}: " + ' | '.join(f"{k} {R['r', n, k][0]*100:.0f}% (MDD {R['r', n, k][1]*100:.0f}) windows {[round(R['rw', n, k, i][0]*100) for i in range(4)]}" for k in ETF))
    beat = lambda a, b: sum(bool(R['rj', a, i][0] > R['rj', b, i][0]) for i in range(20))
    print(f"rule top 30 jackknife: XLE beats USO+UNG {beat('XLE', 'USO+UNG')}/20, XLE beats none {beat('XLE', 'none')}/20, none beats USO+UNG {beat('none', 'USO+UNG')}/20")
    for k in ('c1', 'no'):
        print(f"our list, {k} beats LIVE, jackknife seeds 11/13/17/19:", [sum(bool(R['j', k, s, i][0] > R['j', 'LIVE', s, i][0]) for i in range(20)) for s in (11, 13, 17, 19)])
    for y, (a, b) in enumerate(YR):
        m = lambda k: sorted(R['y', k, y, c][0] for c in CAPS)[2] * 100
        print(f"{a[:4]}: LIVE {m('LIVE'):+.0f}% c1 {m('c1'):+.0f}% (median of {len(CAPS)} capitals), c1 ahead on {sum(bool(R['y', 'c1', y, c][0] > R['y', 'LIVE', y, c][0]) for c in CAPS)}/{len(CAPS)}")

"""2026-12-26: does the hold-gate (d1: a held satellite must keep confidence >= x) also help on the point-in-time RULE list
(top-N most-traded S&P 500 members at each quarter, exp_1225_universe.py), the least hindsight-biased universe we have?
Same rules as LIVE otherwise. Informs only (not a ship-bar test). Output: research/data/exp_1226d.txt"""
import os, random, sys
import fast_eval  # sets one thread per worker
from multiprocessing import Pool
import exp_1225_universe as X
H = X.H


def job(a):
    n, x, start, end, seed_i = a
    keep = None
    if seed_i is not None:
        every = sorted(X.dollar_volume().columns)
        keep = set(random.Random(100 + seed_i).sample(every, int(len(every) * 0.7)))
    u, p, mem = X.build(('rule', n), 'full', keep)
    H.MEMBERS_FN = mem
    H._GROUPS = X.semi_groups(u)
    r = H.simulate(u, H.replace(p, held_conf_min=x), start, end)
    return r['ret'], r['mdd'], r['orders']


if __name__ == '__main__':
    XS = (None, 44.0, 55.0, 66.0)
    J = [(n, x, X.START, X.END, None) for n in (20, 30, 50) for x in XS]
    J += [(30, x, a, b, None) for a, b in X.WINS for x in (None, 55.0)]
    J += [(30, x, X.START, X.END, i) for i in range(20) for x in (None, 55.0)]
    with Pool(fast_eval.WORKERS) as pool:
        R = dict(zip(J, pool.imap(job, J, chunksize=1)))
    for n in (20, 30, 50):
        print(f"rule top {n}: " + ' | '.join(f"gate {x or 'off'}: {R[n, x, X.START, X.END, None][0]*100:.0f}% MDD {R[n, x, X.START, X.END, None][1]*100:.0f} orders {R[n, x, X.START, X.END, None][2]}" for x in XS))
    print("top 30, windows, gate 55 minus off (pts):", [round(100 * (R[30, 55.0, a, b, None][0] - R[30, None, a, b, None][0])) for a, b in X.WINS])
    print("top 30, jackknife, gate 55 beats off:", sum(bool(R[30, 55.0, X.START, X.END, i][0] > R[30, None, X.START, X.END, i][0]) for i in range(20)), "/20")

"""2026-12-26: trying to break e7 (d1 hold-gate 55 + c1 XLE for USO/UNG) against LIVE and against c1 alone.
Paired capital sweep (full period and in-sample), start dates, 3 more jackknife seeds, neighbouring thresholds.
Output: research/data/exp_1226b.txt"""
import sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, 'research')
from multiprocessing import Pool
import fast_eval
from shipbar import LIVE_PARAMS as T, jack_pairs, _score
from harness import *
END, S0, IS1 = '2026-12-26', '2020-03-01', '2023-03-01'
C1 = replace(T, sat_exclude=('USO', 'UNG'))
E7 = replace(C1, held_conf_min=55.0)
CFG = {'LIVE': ('', T), 'c1': ('+xle', C1), 'e7': ('+xle', E7)}
CAPS = range(4000, 6001, 100)
STARTS = ('2020-03-01', '2021-01-01', '2022-01-01', '2023-01-01', '2024-01-01')

if __name__ == '__main__':
    jobs = {}
    for n, (sfx, p) in CFG.items():
        for u in ('full', 'static'):
            U = universe(u + sfx)
            for c in CAPS:
                jobs['cap', n, u, c] = (U, replace(p, capital=c), S0, END)
                if u == 'full':
                    jobs['is', n, u, c] = (U, replace(p, capital=c), S0, IS1)
            for st in STARTS:
                jobs['start', n, u, st] = (U, p, st, END)
    for seed in (11, 13, 17):
        for i, (b, c) in enumerate(jack_pairs('+xle', seed=seed)):
            jobs['jack', 'LIVE', seed, i] = (b, T, S0, END)
            jobs['jack', 'c1', seed, i] = (c, C1, S0, END)
            jobs['jack', 'e7', seed, i] = (c, E7, S0, END)
    for x in (40.0, 50.0, 60.0, 70.0):
        for u in ('full', 'static'):
            jobs['thr', 'e7', u, x] = (universe(u + '+xle'), replace(E7, held_conf_min=x), S0, END)
    with Pool(fast_eval.WORKERS) as pool:
        R = dict(zip(jobs, pool.imap(fast_eval._job, jobs.values(), chunksize=2)))
    med = lambda v: sorted(v)[len(v) // 2]
    for u in ('full', 'static'):
        for a, b in (('e7', 'LIVE'), ('c1', 'LIVE'), ('e7', 'c1')):
            A, B = [R['cap', a, u, c] for c in CAPS], [R['cap', b, u, c] for c in CAPS]
            print(f"{u:6s} {a} vs {b}: capitals {sum(x['ret'] > y['ret'] for x, y in zip(A, B))}/{len(A)}, median {med([x['ret'] for x in A])*100:.0f}% vs "
                  f"{med([x['ret'] for x in B])*100:.0f}%, median MDD {med([x['mdd'] for x in A])*100:.1f} vs {med([x['mdd'] for x in B])*100:.1f}; starts "
                  + ' '.join(f"{s[:4]}: {R['start', a, u, s]['ret']*100:.0f}/{R['start', b, u, s]['ret']*100:.0f}" for s in STARTS))
    for n in ('c1', 'e7'):
        print(f"in-sample full (CAGR/MDD): {n} beats LIVE on {sum(_score(R['is', n, 'full', c]) > _score(R['is', 'LIVE', 'full', c]) for c in CAPS)}/{len(CAPS)} capitals")
        print(f"jackknife {n} vs LIVE, seeds 11/13/17:", [sum(R['jack', n, s, i]['ret'] > R['jack', 'LIVE', s, i]['ret'] for i in range(20)) for s in (11, 13, 17)])
    print("jackknife e7 vs c1, seeds 11/13/17:", [sum(R['jack', 'e7', s, i]['ret'] > R['jack', 'c1', s, i]['ret'] for i in range(20)) for s in (11, 13, 17)])
    for x in (40.0, 50.0, 60.0, 70.0):
        print(f"e7 threshold {x:.0f}: " + ', '.join(f"{u} {R['thr', 'e7', u, x]['ret']*100:.0f}% MDD {R['thr', 'e7', u, x]['mdd']*100:.1f} orders {R['thr', 'e7', u, x]['orders']}" for u in ('full', 'static')))

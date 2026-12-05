"""2026-12-05: c1 = XLE as a satellite instead of USO/UNG. (a) full ship bar (evaluate) for c1; (b) jackknife on 3 more seeds;
(c) is the walk-forward miss path noise? In-sample (2020-03..2023-03) CAGR/MDD score of c1 vs LIVE over 21 starting capitals and
4 IS start dates, both universes. Output: research/data/exp_1205d.txt"""
import os, sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, 'research')
from multiprocessing import Pool
import shipbar
from shipbar import LIVE_PARAMS as T, evaluate, jack_pairs, _score
from harness import *

shipbar.END = '2026-12-05'
shipbar.OOS = ('2023-03-01', shipbar.END)
shipbar.WINS = WINDOWS[:-1] + [(WINDOWS[-1][0], shipbar.END)]
C1 = replace(T, sat_exclude=('USO', 'UNG'))
CAPS = [4000.0 + 100 * k for k in range(21)]
IS_STARTS = ['2020-03-01', '2020-06-01', '2020-09-01', '2021-01-04']


def job(k):
    kind, arg = k
    if kind == 'eval':
        return k, evaluate('c1_xle_for_uso_ung', [('+xle', C1)], 0, live=T)[1]
    if kind == 'jack':
        w = sum(simulate(c, C1, shipbar.START, shipbar.END)['ret'] > simulate(b, T, shipbar.START, shipbar.END)['ret']
                for b, c in jack_pairs('+xle', seed=arg))
        return k, f'jack seed {arg}: {w}/20'
    u, cap, st = arg
    a = _score(simulate(universe(u + '+xle'), replace(C1, capital=cap), st, '2023-03-01'))
    b = _score(simulate(universe(u), replace(T, capital=cap), st, '2023-03-01'))
    return k, (a, b)


if __name__ == '__main__':
    jobs = [('eval', 0)] + [('jack', s) for s in (11, 13, 17)]
    jobs += [('is', (u, c, '2020-03-01')) for u in ('full', 'static') for c in CAPS]
    jobs += [('is', (u, 5000.0, s)) for u in ('full', 'static') for s in IS_STARTS]
    with Pool(os.cpu_count() - 1) as pool:
        res = dict(pool.map(job, jobs))
    print(res[('eval', 0)].replace('np.float64(', '').replace(')', ''))
    for s in (11, 13, 17):
        print(res[('jack', s)])
    for u in ('full', 'static'):
        caps = [res[('is', (u, c, '2020-03-01'))] for c in CAPS]
        print(f'{u}: IS score c1 > LIVE on {sum(a > b for a, b in caps)}/21 capitals; median c1 {sorted(a for a, _ in caps)[10]:.2f} vs LIVE {sorted(b for _, b in caps)[10]:.2f}')
        sts = [res[('is', (u, 5000.0, s))] for s in IS_STARTS]
        print(f'{u}: IS score by start {IS_STARTS}: ' + ', '.join(f'{a:.2f} vs {b:.2f}' for a, b in sts))

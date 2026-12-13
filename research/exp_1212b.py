"""2026-12-12: trying to break / re-centre d1 (held satellite must keep confidence >= x). Sweep x, ship bar at centres 55 and 60,
paired capital sweep and start dates on both universes. Output: research/data/exp_1212b.txt"""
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
END = shipbar.END
r = replace
XS = (30.0, 40.0, 44.0, 48.0, 50.0, 55.0, 60.0, 66.0, 70.0)


def sweep(x):
    out = []
    for u in ('full', 'static'):
        out.append(simulate(universe(u), r(T, held_conf_min=x), '2020-03-01', END))
    return x, out


def bar(c):
    grid = [('', r(T, held_conf_min=x)) for x in (c * 0.8, c, c * 1.2)]
    return evaluate(f'd1_center_{c:.0f}', grid, 1, live=T)


def paths(args):
    u, cap, start, x = args
    a = simulate(universe(u), r(T, capital=cap, held_conf_min=x), start, END)['ret']
    b = simulate(universe(u), r(T, capital=cap), start, END)['ret']
    return u, cap, start, x, a, b


if __name__ == '__main__':
    with Pool(max(os.cpu_count() - 1, 1)) as pool:
        for x, (f, s) in pool.imap(sweep, XS):
            print(f"x={x:4.0f} full {f['ret']*100:8.1f}% mdd {f['mdd']*100:4.1f} ord {f['orders']}  static {s['ret']*100:6.1f}% mdd {s['mdd']*100:4.1f} ord {s['orders']}", flush=True)
        for ok, line in pool.imap(bar, (55.0, 60.0)):
            print(line, flush=True)
        for x in (50.0, 60.0):
            jobs = [(u, c, '2020-03-01', x) for u in ('full', 'static') for c in range(4000, 6001, 100)]
            jobs += [(u, 5000, st, x) for u in ('full', 'static') for st in ('2020-03-01', '2021-01-01', '2022-01-01', '2023-01-01')]
            res = pool.map(paths, jobs)
            for u in ('full', 'static'):
                cs = [z for z in res if z[0] == u and z[2] == '2020-03-01' and True]
                cw = sum(z[4] > z[5] for z in cs if z[1] != 5000 or True)
                st = [z for z in res if z[0] == u and z[1] == 5000]
                print(f"x={x:.0f} {u}: capital paths win {sum(z[4] > z[5] for z in res if z[0]==u and z[2]=='2020-03-01')}/{len([z for z in res if z[0]==u and z[2]=='2020-03-01'])}; "
                      f"starts {[(z[2][:4], round(z[4]*100), round(z[5]*100)) for z in st if z[2] != '2020-03-01' or True]}", flush=True)

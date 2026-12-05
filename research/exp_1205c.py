"""2026-12-05: try to break b5 (XLE + XLB as satellites instead of USO/UNG). Decomposition (exclusion vs addition), in-sample /
OOS split as the walk-forward scores it, paired capital sweep $4.0k..$6.0k (21 paths) and 4 start dates on both universes,
rolling windows on static, and the round trips XLE/XLB/USO/UNG made. Output: research/data/exp_1205c.txt"""
import os, sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, 'research')
from multiprocessing import Pool
import numpy as np
from shipbar import LIVE_PARAMS as T, _score
from harness import *

END = '2026-12-05'
STARTS = ['2020-03-01', '2021-01-04', '2022-01-03', '2023-01-03']
CAPS = [4000.0 + 100 * k for k in range(21)]
WINS = WINDOWS[:-1] + [(WINDOWS[-1][0], END)]
r = replace
X = ('USO', 'UNG')
CFG = {
    'LIVE': ('', T),
    'm2 no USO/UNG': ('', r(T, sat_exclude=X)),
    '+XLE+XLB, keep USO/UNG': ('+energyeq', T),
    'b5 +XLE+XLB, no USO/UNG': ('+energyeq', r(T, sat_exclude=X)),
    '+XLE, no USO/UNG': ('+xle', r(T, sat_exclude=X)),
    '+XLB, no USO/UNG': ('+xlb', r(T, sat_exclude=X)),
    '+XLE+XLB, no UNG only': ('+energyeq', r(T, sat_exclude=('UNG',))),
    '+XLE+XLB, no USO/UNG/DBC': ('+energyeq', r(T, sat_exclude=X + ('DBC',))),
}


def one(name):
    sfx, p = CFG[name]
    out = {}
    for u in ('static', 'full'):
        U = universe(u + sfx)
        out[u] = dict(caps=[simulate(U, r(p, capital=c), STARTS[0], END)['ret'] for c in CAPS],
                      starts=[simulate(U, p, s, END)['ret'] for s in STARTS],
                      wins=[simulate(U, p, a, b) for a, b in WINS],
                      full=simulate(U, p, STARTS[0], END),
                      IS=simulate(U, p, '2020-03-01', '2023-03-01'), OOS=simulate(U, p, '2023-03-01', END))
    return name, out


if __name__ == '__main__':
    for u in ('static', 'full'):
        for nm in ('LIVE', 'b5 +XLE+XLB, no USO/UNG'):
            sfx, p = CFG[nm]
            res = simulate(universe(u + sfx), p, STARTS[0], END, record=True)
            trips = {}
            for sym, pnl, why, ed, xd, closed in res['trades']:
                trips.setdefault(sym, []).append(pnl)
            com = {s: (len(v), round(sum(v))) for s, v in trips.items() if s in ('USO', 'UNG', 'DBC', 'XLE', 'XLB')}
            print(f'{u} {nm}: legs (n, $pnl) {com} | final ${round(res["final"])} | holds {res["holdings"]}')
    with Pool(min(len(CFG), os.cpu_count() - 1)) as pool:
        out = dict(pool.map(one, list(CFG)))
    base = out['LIVE']
    for u in ('static', 'full'):
        print(f'\n=== {u}, to {END} ===')
        for name, o in out.items():
            b, c = base[u], o[u]
            wc = sum(x > y for x, y in zip(c['caps'], b['caps']))
            ws = sum(x > y for x, y in zip(c['starts'], b['starts']))
            wn = sum(x['ret'] > y['ret'] for x, y in zip(c['wins'], b['wins']))
            print(f"{name:26s} $5k {c['full']['ret']*100:8.0f}% mdd {c['full']['mdd']*100:4.1f} | IS {c['IS']['ret']*100:6.0f}% mdd {c['IS']['mdd']*100:4.1f} "
                  f"score {_score(c['IS']):.2f} | OOS {c['OOS']['ret']*100:6.0f}% mdd {c['OOS']['mdd']*100:4.1f} | caps {wc}/21 med {np.median(c['caps'])*100:6.0f}% "
                  f"min {min(c['caps'])*100:5.0f}% | starts {ws}/4 {[round(x*100) for x in c['starts']]} | win {wn}/4 "
                  f"{[round(w['ret']*100,1) for w in c['wins']]} mdd {[round(w['mdd']*100,1) for w in c['wins']]}")

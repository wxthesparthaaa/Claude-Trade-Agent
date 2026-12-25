"""2026-12-25b, POST-HOC (added after exp_1225's result was seen, so it can inform but not ship): the rule-built list against the SAME
current rules on the older hand-picked "static" list (research/README: the honest guardrail), since the full live list is inflated by
names picked after their run. Output: research/data/exp_1225b.txt"""
import os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from multiprocessing import Pool
import exp_1225_universe as X

LIVE_C, H = X.LIVE_C, X.H
OLD = dict(base='static')


def one(n):
    cand = ('rule', n)
    rc = [X.sim(cand, a, b) for a, b in X.WINS]
    rb = [X.sim(LIVE_C, a, b, **OLD) for a, b in X.WINS]
    full_c, full_b = X.sim(cand), X.sim(LIVE_C, **OLD)
    rng = random.Random(7)
    old_sats = [s for s, v in H.universe('static').items() if v == 'satellite']
    every = sorted(X.dollar_volume().columns)
    jw = sum(X.sim(cand, keep=set(rng.sample(every, int(len(every) * 0.7))))['ret']
             > X.sim(LIVE_C, keep=set(rng.sample(old_sats, int(len(old_sats) * 0.7))), **OLD)['ret'] for _ in range(20))
    oc, ob = X.sim(cand, *X.OOS), X.sim(LIVE_C, *X.OOS, **OLD)
    return (f"rule top {n:2d} vs old list: full {full_c['ret']*100:.0f}% vs {full_b['ret']*100:.0f}% (mdd {full_c['mdd']*100:.0f} vs {full_b['mdd']*100:.0f}); "
            f"windows {sum(x['ret'] > y['ret'] for x, y in zip(rc, rb))}/4 {[round((x['ret'] - y['ret']) * 100) for x, y in zip(rc, rb)]}; "
            f"jackknife {jw}/20; 2023-03 on {oc['ret']*100:.0f}% vs {ob['ret']*100:.0f}% (mdd {oc['mdd']*100:.0f} vs {ob['mdd']*100:.0f})")


if __name__ == '__main__':
    with Pool(max(os.cpu_count() - 1, 1)) as pool:
        lines = pool.map(one, [20, 30, 50])
    r = X.sim(LIVE_C, **OLD)
    yr = [f"{y} {X.sim(LIVE_C, f'{y}-03-01' if y == 2020 else f'{y}-01-01', f'{y}-12-31' if y < 2026 else X.END, **OLD)['ret']*100:+.0f}%" for y in range(2020, 2027)]
    lines.append(f"current rules on the old list by year: {'  '.join(yr)}; since 8/12 {X.sim(LIVE_C, '2026-08-12', X.END, **OLD)['ret']*100:+.0f}%")
    text = '\n'.join(lines)
    open(os.path.join(X.HERE, 'data', 'exp_1225b.txt'), 'w', encoding='utf-8').write(text)
    print(text)

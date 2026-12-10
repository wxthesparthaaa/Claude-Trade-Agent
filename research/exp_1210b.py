"""2026-12-10b (reel: trade clean charts that surf the 9 / 21-day averages). Was: 2026-12-10 (user: a "how to read a stock" post -- price/open/high/low, candles, EMA 20/50, volume, market cap, P/E, 52-week range,
dividend yield -- "apply the methodology"). The only rules in it the harness has not already tested are the EMA 20/50 ones
(volume ratio, 52-week high and moving-average stacks were tested earlier and failed). Against the current live growth config
(big-bet, no halt): entry gate close>EMA20>EMA50, exit when EMA20 crosses below EMA50, and both. Static + full universe, $4k/$5k/$6k
and four start dates. Output: research/data/exp_1210b.txt"""
import os, sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, 'research')
from multiprocessing import Pool
from shipbar import LIVE_PARAMS as T
from harness import *

END = '2026-11-20'
STARTS = ['2020-03-01', '2021-01-04', '2022-01-03', '2023-01-03']
CFG = {  # 2026-12-10b: "clean charts surf the 9 and 21 day averages" reel
    'LIVE': T,
    'buy only on a dip: close <= 2% above EMA21': replace(T, pullback_max=0.02),
    'buy only on a dip: close <= 5% above EMA21': replace(T, pullback_max=0.05),
    'buy only on a dip: close <= 10% above EMA21': replace(T, pullback_max=0.10),
    'sell on a close below EMA21': replace(T, stack_exit='e21'),
    'sell on a close below EMA9': replace(T, stack_exit='e9'),
    'dip to 5% + sell below EMA21': replace(T, pullback_max=0.05, stack_exit='e21'),
}


def one(name):
    p = CFG[name]
    out = {}
    for uname in ('static', 'full'):
        u = universe(uname)
        out[uname] = {'caps': [simulate(u, replace(p, capital=c), STARTS[0], END) for c in (4000.0, 5000.0, 6000.0)],
                      'starts': [simulate(u, p, s, END) for s in STARTS]}
    return name, out


if __name__ == '__main__':
    with Pool(max(os.cpu_count() - 1, 1)) as pool:
        res = pool.map(one, list(CFG))
    lines = []
    for uname in ('static', 'full'):
        lines.append(f'\n=== {uname} universe, to {END} ===')
        lines.append(f"{'config':34s} | {'$5k':>8} {'MDD':>5} {'orders':>6} | {'$4k/$5k/$6k':>20} | {'starts 2020/21/22/23':>30} | {'min':>6}")
        for name, r in res:
            c, s = r[uname]['caps'], r[uname]['starts']
            allr = [x['ret'] * 100 for x in c + s]
            lines.append(f"{name:34s} | {c[1]['ret']*100:7.0f}% {c[1]['mdd']*100:5.1f} {c[1]['orders']:6d} | "
                         f"{' '.join(f'{x['ret']*100:6.0f}' for x in c):>20} | {' '.join(f'{x['ret']*100:7.0f}' for x in s):>30} | {min(allr):6.0f}")
    text = '\n'.join(lines)
    open('research/data/exp_1210b.txt', 'w', encoding='utf-8').write(text)
    print(text)

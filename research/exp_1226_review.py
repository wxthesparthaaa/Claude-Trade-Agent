"""Review for the 12/18 -> 12/24 week (and the unreported 12/11 -> 12/18 week): benchmarks, growth marks, harness LIVE counterfactual.
Output: research/data/exp_1226_review.txt"""
import sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, 'research')
import pandas as pd
from harness import *
from shipbar import LIVE_PARAMS as T
C = {}
for s in ('SPY', 'QQQ', 'AAPL', 'USO', 'MSFT', 'CRM', 'META', 'XLE'):
    c = C[s] = pd.read_csv(os.path.join(BARS, f'{s}.csv'), index_col=0, parse_dates=True)['close'].loc[:'2026-12-25']
    a, b, d, i = (c.loc[:x].iloc[-1] for x in ('2026-12-11', '2026-12-18', '2026-12-25', '2026-08-12'))
    print(f"{s}: {a:.2f} -> {b:.2f} -> {d:.2f} | wk 12/18 {100*(b/a-1):+.2f}% wk 12/24 {100*(d/b-1):+.2f}% since 8/12 {100*(d/i-1):+.2f}% last bar {c.index[-1]:%m-%d}")
mark = lambda day: 5 * C['AAPL'].loc[:day].iloc[-1] + 14 * C['USO'].loc[:day].iloc[-1] - 90.4745
m0, m1 = mark('2026-12-18'), mark('2026-12-25')
print(f"growth close mark 12/18 ${m0:.2f} -> 12/24 ${m1:.2f}: week {100*(m1/m0-1):+.2f}%, since $5,000 {100*(m1/5000-1):+.2f}%, from the $5,135 peak {100*(m1/5135-1):+.1f}%")
F = universe('full')
for a, cap in [('2026-12-21', m0), ('2026-12-14', 3427.91), ('2026-11-20', 3630.32), ('2026-10-26', 4634.0)]:
    for n, p in (('LIVE', T), ('momentum rank', replace(T, score_mode='mom'))):
        r = simulate(F, replace(p, capital=cap), a, '2026-12-26', record=True)
        print(f"{n:14s} from {a} ${cap:.0f}: {r['ret']*100:+6.2f}% final ${r['final']:.0f} holds {r['holdings']} orders {r['orders']}")

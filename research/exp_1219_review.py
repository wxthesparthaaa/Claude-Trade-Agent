"""2026-12-19 weekly review (run 12/20): benchmarks (12/11 close -> 12/18 close and since 8/12), growth close mark from real
positions, and the harness LIVE counterfactual over the live week. Output: research/data/exp_1219_review.txt"""
import sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, 'research')
import pandas as pd
from harness import *
from shipbar import LIVE_PARAMS as T
C = {}
for s in ('SPY', 'QQQ', 'CRM', 'USO', 'MSFT', 'AAPL', 'XLE', 'META', 'AMZN'):
    c = pd.read_csv(os.path.join(BARS, f'{s}.csv'), index_col=0, parse_dates=True)['close']
    C[s] = c
    w0, w1, i0 = c.loc[:'2026-12-11'].iloc[-1], c.loc[:'2026-12-18'].iloc[-1], c.loc[:'2026-08-12'].iloc[-1]
    print(f"{s}: 12/11 {w0:.2f} -> 12/18 {w1:.2f} week {100*(w1/w0-1):+.2f}%  since 8/12 {100*(w1/i0-1):+.2f}%")
close = 5 * C['AAPL'].loc['2026-12-18'] + 14 * C['USO'].loc['2026-12-18'] - 90.4745
print(f"growth 12/18 close mark (AAPL 5 + USO 14 - 90.47 cash): ${close:.2f}; week {100*(close/3427.91-1):+.2f}%, since $5,000 {100*(close/5000-1):+.2f}%")
F = universe('full')
for a, cap in [('2026-12-14', 3427.91), ('2026-11-20', 3854.0), ('2026-08-12', 5000.0)]:
    r = simulate(F, replace(T, capital=cap), a, '2026-12-19', record=True)
    print(f"LIVE from {a} ${cap:.0f}: ret {r['ret']*100:6.2f}% final ${r['final']:.0f} holds {r['holdings']} orders {r['orders']} "
          f"trades {[(t[0], t[2], str(t[4])[:10]) for t in r['trades'] if str(t[4]) >= '2026-12-14']}")
r = simulate(F, T, '2020-03-01', '2026-12-19', record=True)
print('long path (2020-03, $5k) holds', r['holdings'], 'last trades', [(t[0], t[2], str(t[4])[:10]) for t in r['trades'][-6:]])

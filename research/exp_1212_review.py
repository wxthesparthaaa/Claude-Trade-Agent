"""2026-12-12 weekly review: benchmarks (SPY/QQQ/CRM/USO, 12/04 close -> 12/11 close and since 8/12) and the harness LIVE
counterfactual over the live week (fresh start at live equity) plus the long-path holdings. Output: research/data/exp_1212_review.txt"""
import sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, 'research')
import pandas as pd
from harness import *
from shipbar import LIVE_PARAMS as T, PRE_1124_PARAMS as P0
for s in ('SPY', 'QQQ', 'CRM', 'USO', 'VOO', 'XLE', 'MSFT', 'META'):
    df = pd.read_csv(os.path.join(BARS, f'{s}.csv'), index_col=0, parse_dates=True)
    c = df['close']
    w0, w1, i0 = c.loc[:'2026-12-04'].iloc[-1], c.loc[:'2026-12-11'].iloc[-1], c.loc[:'2026-08-12'].iloc[-1]
    print(f"{s}: 12/04 {w0:.2f} -> 12/11 {w1:.2f} week {100*(w1/w0-1):+.2f}%  since 8/12 {100*(w1/i0-1):+.2f}%  last bars {list(c.index[-6:].strftime('%m-%d'))}")
F = universe('full')
for name, p in [('LIVE (big-bet)', T), ('pre-11/24 (index core)', P0)]:
    for a, cap in [('2026-12-07', 3667.57), ('2026-11-20', 3854.0), ('2026-08-12', 5000.0)]:
        r = simulate(F, replace(p, capital=cap), a, '2026-12-12', record=True)
        print(f"{name:24s} from {a} ${cap:.0f}: ret {r['ret']*100:6.2f}% final ${r['final']:.0f} holds {r['holdings']} orders {r['orders']}")
r = simulate(F, T, '2020-03-01', '2026-12-12', record=True)
print('long path (2020-03, $5k) holds', r['holdings'], 'cash', round(r['cash']), 'last trades', [(t[0], t[2], str(t[4])[:10]) for t in r['trades'][-6:]])

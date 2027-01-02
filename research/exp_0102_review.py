"""Review for the 2026-12-24 -> 12-31 week: benchmarks, Tiger reconciliation, growth marks, harness LIVE counterfactual.
Output: research/data/exp_0102_review.txt"""
import json, sys, warnings
warnings.filterwarnings('ignore')
sys.path[:0] = ['research', 'src']
import pandas as pd
from harness import *
from shipbar import LIVE_PARAMS as T, PRE_1124_PARAMS
A, B, END = '2026-12-25', '2026-12-31', '2027-01-02'
C = {}
for s in ('SPY', 'QQQ', 'AAPL', 'USO', 'XLE', 'MSFT', 'META', 'GLD'):
    c = C[s] = pd.read_csv(os.path.join(BARS, f'{s}.csv'), index_col=0, parse_dates=True)['close']
    a, b, i = (c.loc[:x].iloc[-1] for x in (A, B, '2026-08-12'))
    print(f"{s}: {a:.2f} -> {b:.2f} | week {100*(b/a-1):+.2f}% since 8/12 {100*(b/i-1):+.2f}% last bar {c.index[-1]:%m-%d}")
mark = lambda day: 5 * C['AAPL'].loc[:day].iloc[-1] + 14 * C['USO'].loc[:day].iloc[-1] - 90.4745
m0, m1 = mark(A), mark(B)
print(f"growth close mark ${m0:.2f} -> ${m1:.2f}: week {100*(m1/m0-1):+.2f}%, since $5,000 {100*(m1/5000-1):+.2f}%, from the $5,135 peak {100*(m1/5135-1):+.1f}%")
h = json.load(open('config/strategy_ledger_dividend.json'))['history']
at = lambda d: [x['capital'] for x in h if x['date'] <= d][-1]
print(f"dividend ledger {at(A):.0f} -> {at(B):.0f}: week {100*(at(B)/at(A)-1):+.2f}%, since $30,000 {100*(at(B)/30000-1):+.2f}%")
for day in json.load(open('config/decision_log.json'))[-10:]:
    d = day['decisions']
    print(day['date'], {k: sum(x['action'] == k for x in d) for k in {x['action'] for x in d}}, [(x['symbol'], x['reason'][:70]) for x in d if x['action'] not in ('reject',)][:4],
          'DD' if any('Max drawdown' in x['reason'] for x in d) else '', [x['symbol'] for x in d if 'event guard' in x['reason'] or 'exceeding cap' in x['reason']])
F = universe('full')
for a, cap in [('2026-12-28', m0), ('2026-12-14', 3427.91), ('2026-11-20', 3630.32)]:
    for n, p in (('LIVE', T), ('momentum rank', replace(T, score_mode='mom')), ('pre-11/24', PRE_1124_PARAMS)):
        r = simulate(F, replace(p, capital=cap), a, END, record=True)
        print(f"{n:14s} from {a} ${cap:.0f}: {r['ret']*100:+6.2f}% final ${r['final']:.0f} holds {r['holdings']} orders {r['orders']}")
from tiger_client import get_client_config
from tigeropen.trade.trade_client import TradeClient
for x in TradeClient(get_client_config()).get_positions() or []:
    print('TIGER', x.contract.symbol, x.quantity, round(x.average_cost, 2), x.market_price, round(x.unrealized_pnl, 2))

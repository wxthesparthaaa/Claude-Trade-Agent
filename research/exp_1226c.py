"""2026-12-26 rollback check of 1fd12930 (trend-quality ranking), using the config that was really live on each date:
index core before 11/24, big-bet after. Ranked by trend quality vs momentum (the revert target). Fresh start each leg.
Output: research/data/exp_1226c.txt"""
import json, sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, 'research')
import shipbar as B
from harness import *
F = universe('full')
h = [(x['date'], x['capital']) for x in json.load(open('config/strategy_ledger.json'))['history']]
at = lambda d: [c for k, c in h if k <= d][-1]
LEGS = [('2026-10-26', '2026-11-21', B.PRE_1121_PARAMS), ('2026-11-23', '2026-11-24', B.PRE_1124_PARAMS), ('2026-11-24', '2026-12-26', B.LIVE_PARAMS)]
for mode in ('trendq', 'mom'):
    g, legs = 1.0, []
    for a, b, p in LEGS:
        r = simulate(F, replace(p, score_mode=mode, capital=at('2026-10-23') * g), a, b)['ret']
        legs.append(round(r * 100, 1)); g *= 1 + r
    print(f"{mode:7s} legs {legs} total {100*(g-1):+.1f}%")
live = at('2026-12-25') / at('2026-10-23') - 1
print(f"live (rebuilt ledger) {at('2026-10-23'):.0f} -> {at('2026-12-25'):.0f}: {100*live:+.1f}%")

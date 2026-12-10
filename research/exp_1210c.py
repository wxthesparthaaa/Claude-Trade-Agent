"""2026-12-10c: ship-bar check of the reel's "buy the dip to the 21-day average" entry gate (exp_1210b: pullback_max=0.02 beat LIVE
on both universes). Grid 1% / 1.5% / 2% / 2.5% / 3%, centre 2%. Output: research/data/exp_1210c.txt"""
import sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, 'research')
from shipbar import evaluate, LIVE_PARAMS as T
from harness import replace

grid = [('', replace(T, pullback_max=x)) for x in (0.01, 0.015, 0.02, 0.025, 0.03)]
ok, line = evaluate('dip to EMA21 <= 2%', grid, center=2)
lines = [line]
for c in (1, 3):
    lines.append(evaluate(f'dip to EMA21 <= {(0.01, 0.015, 0.02, 0.025, 0.03)[c] * 100:.1f}%', grid, center=c)[1])
text = '\n'.join(lines)
open('research/data/exp_1210c.txt', 'w', encoding='utf-8').write(text)
print(text)

"""2026-11-29 (user: which untested ideas have the best chance with 23-hour US trading?). Three checks our daily bars CAN answer today:
 A. Weekend-gap cost: of the live stop-outs, how many were triggered on a Monday (weekend gap) vs the 20% a random weekday would give, and
    how much worse than -20% are the Monday fills? (Sunday-night trading is the clearest beneficiary if this is large.)
 B. Where the return is earned: close->open (overnight) vs open->close (intraday) for the two names the bot holds, vs the universe average.
 C. Upper bound for "act earlier than the 9:35 open": rerun LIVE with every scan and fill at the PRIOR CLOSE (op[t] := cl[t-1], signal on closes
    through t-1) -- i.e. a scan at ~4pm/8pm ET filling at that price. Optimistic (a real after-hours/overnight fill differs and is thinner), so if
    it does not clearly beat LIVE the idea is dead; if it does, it is worth a shadow trial.
Output: research/data/exp_1129.txt"""
import os, sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, 'research')
import numpy as np
import pandas as pd
import harness
import shipbar
from shipbar import LIVE_PARAMS as T
from harness import *

END = '2026-11-20'
STARTS = ['2020-03-01', '2021-01-04', '2022-01-03', '2023-01-03']
out = []

# ---------- A: weekday of stop-outs ----------
out.append('=== A. Stop-outs by weekday of the exit fill (LIVE big-bet, trips from inchworm_study) ===')
for uname in ('static', 'full'):
    df = pd.read_csv(f'research/data/inchworm_trips_{uname}.csv', parse_dates=['entry', 'exit'])
    st = df[df['why'].str.startswith('stop')].copy()
    st['dow'] = st['exit'].dt.dayofweek
    mon = st[st['dow'] == 0]
    out.append(f"[{uname}] stop-outs {len(st)}: Mon {int((st.dow==0).sum())} Tue {int((st.dow==1).sum())} Wed {int((st.dow==2).sum())} "
               f"Thu {int((st.dow==3).sum())} Fri {int((st.dow==4).sum())}; mean fill Monday {mon['ret'].mean()*100:+.1f}% vs other days "
               f"{st[st.dow!=0]['ret'].mean()*100:+.1f}% (a stop is at -20%)")

# ---------- B: overnight vs intraday ----------
out.append('\n=== B. Close->open (overnight) vs open->close (intraday), daily means since 2020-03, in basis points ===')
for uname in ('static', 'full'):
    uni = universe(uname)
    idx, op, hi, lo, cl = load_panel(list(uni))
    sat = [s for s in uni if uni[s] == 'satellite' and s in cl.columns]
    on = (op[sat] / cl[sat].shift(1) - 1)['2020-03-01':END]
    intra = (cl[sat] / op[sat] - 1)['2020-03-01':END]
    out.append(f"[{uname}] satellites avg: overnight {on.mean().mean()*1e4:+.1f} bp/day, intraday {intra.mean().mean()*1e4:+.1f} bp/day "
               f"(overnight share of total {on.mean().mean()/(on.mean().mean()+intra.mean().mean())*100:.0f}%)")
    df = pd.read_csv(f'research/data/inchworm_trips_{uname}.csv', parse_dates=['entry', 'exit'])
    ov, it = [], []
    for _, r in df.iterrows():
        s = r['sym']
        seg_on = on[s][(on.index > r['entry']) & (on.index <= r['exit'])]
        seg_in = intra[s][(intra.index >= r['entry']) & (intra.index < r['exit'])]
        ov.append(seg_on.sum()); it.append(seg_in.sum())
    out.append(f"[{uname}] while the bot HOLDS a name: overnight {np.mean(ov)*1e2:+.1f}% and intraday {np.mean(it)*1e2:+.1f}% of simple return per trip "
               f"(n={len(df)})")

# ---------- C: act at the prior close ----------
def with_prior_close_fills(uname):
    uni = universe(uname)
    key = tuple(sorted(uni))
    idx, op, hi, lo, cl = load_panel(list(uni))
    orig = harness._cache[key]
    op2 = cl.shift(1).where(cl.shift(1).notna(), op)
    harness._cache[key] = (idx, op2, hi, lo, cl)
    return key, orig


out.append('\n=== C. Upper bound: scan and fill at the PRIOR CLOSE instead of the 9:35 open (LIVE big-bet, $5k) ===')
out.append(f"{'universe':8s} {'config':22s} " + ' '.join(f'{"start "+s[:4]:>12s}' for s in STARTS) + f" {'MDD(2020)':>10s}")
for uname in ('static', 'full'):
    uni = universe(uname)
    idx, op, hi, lo, cl = load_panel(list(uni))
    live = [simulate(uni, T, s, END) for s in STARTS]
    key, orig = with_prior_close_fills(uname)
    early = [simulate(uni, T, s, END) for s in STARTS]
    harness._cache[key] = orig
    for name, rs in (('LIVE (9:35 open)', live), ('prior-close scan+fill', early)):
        out.append(f"{uname:8s} {name:22s} " + ' '.join(f"{x['ret']*100:11.0f}%" for x in rs) + f" {rs[0]['mdd']*100:9.1f}%")

text = '\n'.join(out)
open('research/data/exp_1129.txt', 'w', encoding='utf-8').write(text)
print(text)

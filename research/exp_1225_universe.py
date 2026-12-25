"""2026-12-25 (user: "start with 1 and 2 and run them through the full test"). Against LIVE big-bet (two satellites at 50%, no halt):
  1. a RULE-BUILT satellite list: each quarter, the N most-traded (126d dollar volume) S&P 500 members AT THAT DATE, dividend-portfolio
     names excluded (idea_backlog #11 / #60). No ETFs, no hand-picking.
  2. a cap of one semiconductor among the two holdings, and no commodity funds (USO, UNG, GLD, SLV, DBC, CPER) in the current list.
Ship bar = research/README.md section 4: walk-forward, >=3/4 windows, jackknife >=13/20, static guardrail, parameter nudges.
Data: research/pit_data.py (Yahoo daily, both sides). The harness is loaded from source with two small in-memory hooks (point-in-time
membership, sector tags for new names) so research/harness.py itself is not edited. Output: research/data/exp_1225.txt
Run: python research/pit_data.py  then  python research/exp_1225_universe.py"""
import json, os, random, sys, types, warnings
warnings.filterwarnings('ignore')
from multiprocessing import Pool
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, '..', 'src'))
PIT = os.path.join(HERE, 'data', 'pit')
END, START = '2026-12-24', '2020-03-01'
IS, OOS = (START, '2023-03-01'), ('2023-03-01', END)
WINS = [('2020-03-01', '2021-09-01'), ('2021-09-01', '2023-03-01'), ('2023-03-01', '2024-09-01'), ('2024-09-01', END)]
COMMODITY = ('USO', 'UNG', 'GLD', 'SLV', 'DBC', 'CPER')


def load_harness():
    src = open(os.path.join(HERE, 'harness.py'), encoding='utf-8').read().replace('\r\n', '\n')

    def patch(old, new):
        nonlocal src
        assert src.count(old) == 1, f'harness changed, hook not found: {old[:60]}'
        src = src.replace(old, new)
    patch("    sleeve = np.array([uni[s] for s in syms])\n",
          "    sleeve = np.array([uni[s] for s in syms])\n    MEMBERS = MEMBERS_FN(syms, idx) if MEMBERS_FN else None\n")
    patch("            if p.min_dvol is not None:\n",
          "            if MEMBERS is not None:\n                eligible &= held | (sleeve != 'satellite') | MEMBERS[t]\n            if p.min_dvol is not None:\n")
    patch("    tags = json.load(open(os.path.join(HERE, '..', 'config', 'sector_tags.json')))\n", "    tags = TAGS\n")
    mod = types.ModuleType('harness_pit')
    mod.__file__ = os.path.join(HERE, 'harness.py')
    sys.modules['harness_pit'] = mod
    exec(compile(src, mod.__file__, 'exec'), mod.__dict__)
    mod.BARS = os.path.join(PIT, 'bars')
    mod.MEMBERS_FN = None
    return mod


H = load_harness()
M = json.load(open(os.path.join(PIT, 'membership.json')))
SECTOR_ID = {'Energy': '10', 'Materials': '15', 'Industrials': '20', 'Consumer Discretionary': '25', 'Consumer Staples': '30',
             'Health Care': '35', 'Financials': '40', 'Information Technology': '45', 'Communication Services': '50', 'Utilities': '55',
             'Real Estate': '60'}
CFG_TAGS = json.load(open(os.path.join(HERE, '..', 'config', 'sector_tags.json')))
H.TAGS = {s: {'gics_sector_id': SECTOR_ID.get(t['sector'])} for s, t in M['tags'].items()}
H.TAGS.update(CFG_TAGS)
SEMIS = {s for s, t in M['tags'].items() if 'Semiconductor' in t['sub']} | {s for s, t in CFG_TAGS.items() if t.get('gics_group_id') == '4530'} \
    | {'AXTI', 'ASX', 'CRDO', 'AEHR', 'ACMR', 'ALAB', 'SKHY', 'TSM', 'ASML', 'ALGM', 'ARM', 'XLNX', 'MXIM'}
H._GROUPS = None

from harness import Params, replace  # noqa: E402  (dataclass helpers)
import shipbar  # noqa: E402
from portfolio_profiles import DIVIDEND_PROFILE  # noqa: E402
LIVE = H.Params(**shipbar.LIVE_PARAMS.__dict__)
CAPPED = H.replace(LIVE, group_cap=1)
DIVIDEND = {e.symbol for e in DIVIDEND_PROFILE.universe}

_members_cache = {}


def members_on(date_iso):
    s = set(M['now'])
    for day, added, removed in M['changes']:          # newest first
        if day <= date_iso:
            break
        if added:
            s.discard(added)
        if removed:
            s.add(removed)
    return s


def dollar_volume():
    if 'dv' not in _members_cache:
        names = sorted({a for _, a, _ in M['changes'] if a} | {r for _, _, r in M['changes'] if r} | set(M['now']))
        frames = {}
        for s in names:
            p = os.path.join(H.BARS, f'{s}.csv')
            if os.path.exists(p) and s not in DIVIDEND:
                f = pd.read_csv(p, parse_dates=['date']).set_index('date')
                frames[s] = f['close'] * f['volume']
        _members_cache['dv'] = pd.DataFrame(frames).sort_index()
    return _members_cache['dv']


def pools(n, keep=None):
    """[(quarter_start, set of the n most-traded members at that date)]. `keep` restricts the candidate names (jackknife)."""
    key = (n, None if keep is None else frozenset(keep))
    if key not in _members_cache:
        dv = dollar_volume()
        avg = dv.rolling(126, min_periods=100).mean().shift(1)          # known at that morning
        first = dv.index.to_series().groupby([dv.index.year, dv.index.quarter]).first()
        out = []
        for day in first:
            row = avg.loc[day].dropna()
            row = row[row.index.isin(members_on(day.date().isoformat()))]
            if keep is not None:
                row = row[row.index.isin(keep)]
            if len(row) >= n:
                out.append((day, set(row.nlargest(n).index)))
        _members_cache[key] = out
    return _members_cache[key]


def members_fn(n, keep=None):
    plist = pools(n, keep)

    def fn(syms, idx):
        mat = np.zeros((len(idx), len(syms)), dtype=bool)
        col = {s: j for j, s in enumerate(syms)}
        for k, (day, pool) in enumerate(plist):
            a = idx.searchsorted(day)
            b = idx.searchsorted(plist[k + 1][0]) if k + 1 < len(plist) else len(idx)
            mat[a:b, [col[s] for s in pool if s in col]] = True
        return mat
    return fn


def rule_universe(n, keep=None):
    u = {s: 'core' for s in H.STATIC_CORE}
    for _, pool in pools(n, keep):
        for s in pool:
            u.setdefault(s, 'satellite')
    return u


def semi_groups(syms):
    return {s: ('4530' if s in SEMIS else s) for s in syms}


# ---- a candidate is (kind, arg): builds (universe, params, membership) for a base list and optional jackknife subset
def build(cand, base='full', keep=None):
    kind, arg = cand
    if kind in ('rule', 'rule_cap'):
        u = rule_universe(arg, keep)
        return u, (CAPPED if kind == 'rule_cap' else LIVE), members_fn(arg, keep)
    u = H.universe(base)
    if keep is not None:
        u = {s: v for s, v in u.items() if v == 'core' or s in keep}
    if kind in ('no_commodity', 'no_commodity_cap'):
        u = {s: v for s, v in u.items() if s not in COMMODITY}
    if kind == 'no_oilgas':
        u = {s: v for s, v in u.items() if s not in ('USO', 'UNG')}
    return u, (CAPPED if kind in ('cap', 'no_commodity_cap') else LIVE), None


def sim(cand, start=START, end=END, base='full', keep=None, record=False):
    u, p, mem = build(cand, base, keep)
    H.MEMBERS_FN = mem
    H._GROUPS = semi_groups(u)
    return H.simulate(u, p, start, end, record=record)


def score(r):
    return r['cagr'] / max(r['mdd'], 0.05)


LIVE_C = ('live', None)
# name: (grid, centre index)
CANDIDATES = {
    'current list, no commodity funds (all 6)': ([('no_commodity', 0)], 0),
    'current list, no USO/UNG': ([('no_oilgas', 0)], 0),
    'current list, max 1 semiconductor': ([('cap', 0)], 0),
    'current list, no commodity + max 1 semi (item 2)': ([('no_commodity_cap', 0)], 0),
    'rule list, top 30 traded (item 1)': ([('rule', 20), ('rule', 30), ('rule', 50)], 1),
    'rule list, top 30 + max 1 semi (items 1+2)': ([('rule_cap', 20), ('rule_cap', 30), ('rule_cap', 50)], 1),
}


def evaluate(name):
    grid, c = CANDIDATES[name]
    cand = grid[c]
    rc = [sim(cand, a, b) for a, b in WINS]
    rb = [sim(LIVE_C, a, b) for a, b in WINS]
    wins = sum(x['ret'] > y['ret'] for x, y in zip(rc, rb))
    wdd = [round((x['mdd'] - y['mdd']) * 100) for x, y in zip(rc, rb)]
    wd = [round((x['ret'] - y['ret']) * 100) for x, y in zip(rc, rb)]
    ok_win = wins >= 3 and max(wdd) <= 5
    fc, fb = sim(cand), sim(LIVE_C)
    # jackknife: drop 30% of the candidate names, and 30% of LIVE's satellites, with a shared seed
    rng = random.Random(7)
    live_sats = [s for s, v in H.universe('full').items() if v == 'satellite']
    every = sorted(dollar_volume().columns)
    jw = 0
    for _ in range(20):
        keep_live = set(rng.sample(live_sats, int(len(live_sats) * 0.7)))
        keep_rule = set(rng.sample(every, int(len(every) * 0.7)))
        keep_c = keep_rule if cand[0].startswith('rule') else keep_live
        jw += sim(cand, keep=keep_c)['ret'] > sim(LIVE_C, keep=keep_live)['ret']
    ok_jack = jw >= 13
    sc, sb = sim(cand, base='static'), sim(LIVE_C, base='static')
    ok_static = (1 + sc['ret']) >= 0.9 * (1 + sb['ret']) and sc['mdd'] - sb['mdd'] <= 0.05
    nres = [round((sim(grid[i])['ret'] - fb['ret']) * 100) for i in (c - 1, c + 1) if 0 <= i < len(grid)]
    ok_nudge = all(d > 0 for d in nres) if nres else True
    opts = [LIVE_C] + grid
    isr = [score(sim(o, *IS)) for o in opts]
    pick = max(range(len(opts)), key=lambda i: isr[i])
    oc, ob = sim(opts[pick], *OOS), sim(LIVE_C, *OOS)
    ok_wf = pick != 0 and oc['ret'] > ob['ret'] and oc['mdd'] - ob['mdd'] <= 0.03
    passed = all((ok_wf, ok_win, ok_jack, ok_static, ok_nudge))
    f = lambda b: 'ok' if b else 'FAIL'
    return (f"{'PASS' if passed else 'fail'}  {name}\n"
            f"      full period {fc['ret']*100:8.0f}% vs live {fb['ret']*100:.0f}%, max drawdown {fc['mdd']*100:.0f} vs {fb['mdd']*100:.0f}, orders {fc['orders']} vs {fb['orders']}\n"
            f"      walk-forward  [{f(ok_wf)}] picked {'LIVE' if pick == 0 else opts[pick]}; out-of-sample {oc['ret']*100:.0f}% vs {ob['ret']*100:.0f}%, mdd {oc['mdd']*100:.0f} vs {ob['mdd']*100:.0f}\n"
            f"      windows       [{f(ok_win)}] beat live in {wins}/4; differences {wd} pts, mdd differences {wdd}\n"
            f"      jackknife     [{f(ok_jack)}] beat live in {jw}/20\n"
            f"      static guard  [{f(ok_static)}] {sc['ret']*100:.0f}% vs {sb['ret']*100:.0f}%, mdd {sc['mdd']*100:.0f} vs {sb['mdd']*100:.0f}\n"
            f"      nudges        [{f(ok_nudge)}] {nres if nres else 'n/a'}")


def context(name):
    """Calendar years and the live window (information only, not used for selection)."""
    cand = CANDIDATES[name][0][CANDIDATES[name][1]] if name else LIVE_C
    cells = [f"{y} {sim(cand, f'{y}-03-01' if y == 2020 else f'{y}-01-01', f'{y}-12-31' if y < 2026 else END)['ret']*100:+5.0f}%" for y in range(2020, 2027)]
    since = sim(cand, '2026-08-12', END)
    return f"  {name or 'LIVE (current list and rules)':50s} " + '  '.join(cells) + f"  | since 8/12 {since['ret']*100:+.0f}% (mdd {since['mdd']*100:.0f})"


if __name__ == '__main__':
    base = sim(LIVE_C)
    last = pools(30)[-1]
    semis30 = sorted(last[1] & SEMIS)
    out = [f'data to {END}; point-in-time members with price data: {dollar_volume().shape[1]}',
           f"LIVE on this data: {base['ret']*100:.0f}% mdd {base['mdd']*100:.0f} (the routine's Tiger-data figure to 12/19: 12,517%, mdd 62)",
           f"rule list this quarter (from {last[0].date()}), top 30: {' '.join(sorted(last[1]))}",
           f"  semiconductors in it: {len(semis30)} of 30 ({' '.join(semis30)})", '']
    with Pool(max(os.cpu_count() - 1, 1)) as pool:
        out += pool.map(evaluate, list(CANDIDATES))
        out += ['', 'Return by calendar year (information only):'] + pool.map(context, [None] + list(CANDIDATES))
    spy = H.load_panel(['SPY'])[4]['SPY']
    qqq = H.load_panel(['QQQ'])[4]['QQQ']
    for n, s in (('SPY (price only)', spy), ('QQQ (price only)', qqq)):
        yr = [f"{y} {(s.loc[f'{y}-01-01' if y > 2020 else '2020-03-01':f'{y}-12-31' if y < 2026 else END].iloc[-1] / s.loc[f'{y}-01-01' if y > 2020 else '2020-03-01':].iloc[0] - 1)*100:+5.0f}%" for y in range(2020, 2027)]
        since = s.loc[:END].iloc[-1] / s.loc[:'2026-08-12'].iloc[-1] - 1
        out.append(f"  {n:50s} " + '  '.join(yr) + f"  | since 8/12 {since*100:+.0f}%")
    text = '\n'.join(out)
    open(os.path.join(HERE, 'data', 'exp_1225.txt'), 'w', encoding='utf-8').write(text)
    print(text)

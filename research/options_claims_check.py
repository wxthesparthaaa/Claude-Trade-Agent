"""2026-12-20 (user: check the "options explained by an $80M trader" reel against reality).
Claims tested, in the reel's own words:
  1. "$100 for the option buys you the exposure of 10x that amount of stock" (leverage)
  2. "if the stock goes up 10-20%, the option might go up 100-200%" / "you could make 300% potentially"
  3. "if the stock goes down 5% ... you lose all of your money, it goes down to zero"
  4. "worst case you lose the $100; best case 5-20x"  (and the implied: this is a good way to get leverage)
Part A prices a one-month at-the-money call with Black-Scholes. Part B replays it on real daily history: every ~month, buy a 30-day
ATM call priced at (trailing 30-day realised vol x k), hold to expiry. k=1.00 is generous to the buyer (real implied vol usually
sits ABOVE realised vol); k=1.15 is closer to the long-run gap. NO historical option prices exist in this project, so this is a model,
not a record. Output: research/data/options_claims_check.txt
"""
import json, math, os, urllib.request
import numpy as np

R = 0.03
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0 Safari/537.36'}
SYMBOLS = ['SPY', 'QQQ', 'AAPL', 'MSFT', 'AMZN', 'NVDA', 'TSLA', 'META', 'KO', 'JNJ', 'XOM', 'JPM', 'INTC', 'BAC']


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs_call(s, k, t, sigma, r=R):
    if t <= 0:
        return max(s - k, 0.0)
    d1 = (math.log(s / k) + (r + sigma ** 2 / 2) * t) / (sigma * math.sqrt(t))
    return s * ncdf(d1) - k * math.exp(-r * t) * ncdf(d1 - sigma * math.sqrt(t))


def closes(sym):
    url = f'https://query1.finance.yahoo.com/v8/finance/chart/{sym}?period1=631152000&period2=1900000000&interval=1d'
    d = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25).read())
    c = d['chart']['result'][0]['indicators']['adjclose'][0]['adjclose']
    return np.array([x for x in c if x is not None], dtype=float)


def part_a(out):
    out.append('=== A. What a 30-day at-the-money call is, by volatility (S=100, strike 100, 30 days) ===')
    out.append(f"{'vol':>5s} {'premium':>8s} {'$ of stock per $100 premium':>28s} {'breakeven move':>15s} | {'value after an instant -5% drop (29d left)':>44s} | at expiry: -5% / +5% / +10% / +20%")
    for sigma in (0.15, 0.25, 0.40, 0.60):
        prem = bs_call(100, 100, 30 / 365, sigma)
        after = bs_call(95, 100, 29 / 365, sigma)
        pay = lambda move: (max(100 * (1 + move) - 100, 0) - prem) / prem * 100
        out.append(f"{sigma*100:4.0f}% {prem:8.2f} {'$' + format(100 / prem * 100, ',.0f') + ' (' + format(100 / prem, '.0f') + 'x)':>28s} {prem:14.1f}% | {(after - prem) / prem * 100:43.0f}% | "
                   f"{pay(-0.05):+.0f}% / {pay(0.05):+.0f}% / {pay(0.10):+.0f}% / {pay(0.20):+.0f}%")
    out.append("   ('$ of stock per $100 premium' = the real leverage; 'breakeven move' = how far the stock must rise by expiry just to get your money back)")


def simulate(c, k, hold=21):
    """Buy one 30-day ATM call every `hold` trading days. Returns per-trade returns on the premium and the stock's own return."""
    opts, stock = [], []
    for t in range(60, len(c) - hold, hold):
        rv = np.std(np.diff(np.log(c[t - 30:t + 1]))) * math.sqrt(252)
        sigma = max(rv * k, 0.08)
        prem = bs_call(c[t], c[t], 30 / 365, sigma)
        payoff = max(c[t + hold] - c[t], 0.0)
        opts.append(payoff / prem - 1)
        stock.append(c[t + hold] / c[t] - 1)
    return np.array(opts), np.array(stock)


def part_b(out, data):
    for k in (1.00, 1.15):
        out.append(f'\n=== B. Buy a 30-day ATM call every month on real history, priced at {k:.2f} x trailing 30-day realised vol ===')
        out.append(f"{'symbol':7s} {'trades':>6s} {'expired worthless':>18s} {'lost >50%':>10s} {'won >=100%':>11s} {'won >=300%':>11s} {'avg return':>11s} {'median':>8s} | {'stock avg/month':>16s}")
        allo, alls = [], []
        for s, c in data.items():
            o, st = simulate(c, k)
            allo.append(o); alls.append(st)
            out.append(f"{s:7s} {len(o):6d} {np.mean(o <= -0.9999)*100:17.0f}% {np.mean(o <= -0.5)*100:9.0f}% {np.mean(o >= 1)*100:10.0f}% {np.mean(o >= 3)*100:10.0f}% "
                       f"{o.mean()*100:+10.0f}% {np.median(o)*100:+7.0f}% | {st.mean()*100:+15.2f}%")
        o, st = np.concatenate(allo), np.concatenate(alls)
        out.append(f"{'ALL':7s} {len(o):6d} {np.mean(o <= -0.9999)*100:17.0f}% {np.mean(o <= -0.5)*100:9.0f}% {np.mean(o >= 1)*100:10.0f}% {np.mean(o >= 3)*100:10.0f}% "
                   f"{o.mean()*100:+10.0f}% {np.median(o)*100:+7.0f}% | {st.mean()*100:+15.2f}%")
        # what happens to money: all-in every month vs 10% of capital in calls (rest in cash) vs just owning the stock
        out.append('   growth of $10,000 over each stock\'s whole history (monthly steps), median across the 14 names:')
        res = {'all-in on calls every month': [], '10% of money in calls, 90% cash': [], 'just own the stock': []}
        ruin = 0
        for s, c in data.items():
            o, st = simulate(c, k)
            res['all-in on calls every month'].append(10000 * np.prod(1 + o))
            res['10% of money in calls, 90% cash'].append(10000 * np.prod(1 + 0.1 * o))
            res['just own the stock'].append(10000 * np.prod(1 + st))
            ruin += np.prod(1 + o) < 100
        for name, v in res.items():
            out.append(f"     {name:36s} median ${np.median(v):>14,.0f}   worst ${min(v):>12,.0f}   best ${max(v):>16,.0f}")
        out.append(f"     names where the all-in calls strategy ended below $100 (a 99% loss): {ruin} of {len(data)}")


if __name__ == '__main__':
    out = []
    part_a(out)
    data = {}
    for s in SYMBOLS:
        try:
            data[s] = closes(s)
        except Exception as e:
            out.append(f'{s}: no data ({e})')
    out.append(f"\nHistory used: {', '.join(f'{s} {len(c)/252:.0f}y' for s, c in data.items())}")
    part_b(out, data)
    text = '\n'.join(out)
    os.makedirs('research/data', exist_ok=True)
    open('research/data/options_claims_check.txt', 'w', encoding='utf-8').write(text)
    print(text)

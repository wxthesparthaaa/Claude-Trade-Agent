"""2026-12-10 (user: can we make our own average target and forecast without analysts?). Walk-forward check of a simple
self-made 12-month forecast built only from a stock's own price history, so it works wherever price data works (Render).

Method being tested, at each month-end t (only data up to t is used):
  returns = every overlapping 12-month return in the previous LOOKBACK years
  low / mid / high = the 10th / 50th / 90th percentile of those returns, applied to today's price
Then compare with the price actually seen 12 months later:
  coverage  = share of times the real outcome landed between low and high (a fair 10-90 band should be ~80%)
  mid error = median absolute error of the mid estimate, vs the "no change" guess (today's price)
Universe: a spread of US, SG, HK and AU stocks, full Yahoo history. Output: research/data/own_forecast_check.txt
"""
import json, os, sys, urllib.request
import numpy as np

SYMBOLS = ['NVDA', 'AAPL', 'MSFT', 'KO', 'JNJ', 'XOM', 'INTC', 'TSLA', 'SPY',
           'D05.SI', 'S68.SI', 'C6L.SI', 'Z74.SI', '0700.HK', '0005.HK', '0941.HK', '1299.HK',
           'BHP.AX', 'CBA.AX', 'WES.AX', 'CSL.AX']
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0 Safari/537.36'}
YEAR = 252


def closes(sym):
    url = f'https://query1.finance.yahoo.com/v8/finance/chart/{sym}?period1=0&period2=1900000000&interval=1d'
    d = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20).read())
    c = d['chart']['result'][0]['indicators']['adjclose'][0]['adjclose']
    return np.array([x for x in c if x is not None], dtype=float)


def check(c, lookback_years, pct=(10, 50, 90)):
    hits, mid_err, naive_err, n = 0, [], [], 0
    need = lookback_years * YEAR + YEAR
    for t in range(need, len(c) - YEAR, 21):                  # monthly
        hist = c[t - lookback_years * YEAR:t + 1]
        r = hist[YEAR:] / hist[:-YEAR] - 1                     # trailing overlapping 12-month returns
        lo, mid, hi = (c[t] * (1 + np.percentile(r, p)) for p in pct)
        real = c[t + YEAR]
        hits += lo <= real <= hi
        mid_err.append(abs(mid / real - 1))
        naive_err.append(abs(c[t] / real - 1))
        n += 1
    return n, hits / n if n else float('nan'), np.median(mid_err), np.median(naive_err)


if __name__ == '__main__':
    out = []
    data = {}
    for s in SYMBOLS:
        try:
            data[s] = closes(s)
        except Exception as e:
            out.append(f'{s}: no data ({e})')
    for lb in (3, 5):
        out.append(f'\n=== lookback {lb} years: band = 10th-90th percentile of past 12-month returns ===')
        out.append(f"{'symbol':9s} {'tests':>6s} {'in band':>8s} {'mid err':>8s} {'no-change err':>14s}")
        rows = []
        for s, c in data.items():
            n, cov, me, ne = check(c, lb)
            if n:
                rows.append((n, cov, me, ne))
                out.append(f'{s:9s} {n:6d} {cov*100:7.0f}% {me*100:7.1f}% {ne*100:13.1f}%')
        n = sum(r[0] for r in rows)
        out.append(f"{'ALL':9s} {n:6d} {sum(r[0]*r[1] for r in rows)/n*100:7.0f}% "
                   f"{np.median([r[2] for r in rows])*100:7.1f}% {np.median([r[3] for r in rows])*100:13.1f}%   (coverage weighted by tests; errors = median of stocks)")
    text = '\n'.join(out)
    os.makedirs('research/data', exist_ok=True)
    open('research/data/own_forecast_check.txt', 'w', encoding='utf-8').write(text)
    print(text)


def check_variant(c, kind, lookback_years=5):
    """kind 'pct5_95': 5th-95th percentile of past 12-month returns, mid = 50th.
       kind 'vol': no-change centre, band = +-1.28 x (1-year daily vol x sqrt(252)) in log terms (lognormal 10-90)."""
    hits, n, widths = 0, 0, []
    for t in range(lookback_years * YEAR + YEAR, len(c) - YEAR, 21):
        if kind == 'pct5_95':
            hist = c[t - lookback_years * YEAR:t + 1]
            r = hist[YEAR:] / hist[:-YEAR] - 1
            lo, hi = (c[t] * (1 + np.percentile(r, p)) for p in (5, 95))
        else:
            daily = np.diff(np.log(c[t - YEAR:t + 1]))
            s = daily.std() * np.sqrt(YEAR)
            lo, hi = c[t] * np.exp(-1.2816 * s), c[t] * np.exp(1.2816 * s)
        hits += lo <= c[t + YEAR] <= hi
        widths.append(hi / lo)
        n += 1
    return n, hits / n, np.median(widths)


if __name__ == '__main__':
    extra = ['\n=== variants (5-year lookback) ===', f"{'symbol':9s} {'5-95 pct band':>14s} {'vol band (10-90)':>18s}"]
    tot = {'pct5_95': [0, 0], 'vol': [0, 0]}
    for s, c in data.items():
        a, b = check_variant(c, 'pct5_95'), check_variant(c, 'vol')
        for k, v in (('pct5_95', a), ('vol', b)):
            tot[k][0] += v[0]; tot[k][1] += v[0] * v[1]
        extra.append(f'{s:9s} {a[1]*100:13.0f}% {b[1]*100:17.0f}%')
    extra.append(f"{'ALL':9s} {tot['pct5_95'][1]/tot['pct5_95'][0]*100:13.0f}% {tot['vol'][1]/tot['vol'][0]*100:17.0f}%   (share of real 12-month outcomes inside the band)")
    print('\n'.join(extra))
    open('research/data/own_forecast_check.txt', 'a', encoding='utf-8').write('\n' + '\n'.join(extra))

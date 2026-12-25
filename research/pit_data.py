"""Point-in-time S&P 500 data for rule-built universe tests (idea_backlog #11 / #60).
Membership: Wikipedia's current constituents (with GICS sector / sub-industry) walked backwards through "Historical components of the
S&P 500". Prices: Yahoo daily split-adjusted OHLCV from 2018-06, written in harness format to research/data/pit/bars/ (gitignored;
re-run to rebuild). Also fetches every symbol the live growth lists use, so both sides of a comparison share one data source.
Known limit: companies since delisted usually have no Yahoo history, so the rule list still carries some survivorship (the script
prints the coverage). Run: python research/pit_data.py"""
import csv, datetime as dt, json, os, re, sys, time, urllib.request
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'data', 'pit')
BARS = os.path.join(OUT, 'bars')
UA = {'User-Agent': 'research-script/1.0'}
FROM = dt.date(2018, 6, 1)


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read().decode('utf-8')


class Tables(HTMLParser):
    def __init__(self):
        super().__init__(); self.tables = []; self.row = None; self.cell = None; self.depth = 0

    def handle_starttag(self, t, a):
        if t == 'table' and 'wikitable' in dict(a).get('class', ''):
            self.tables.append([]); self.depth = 1
        elif self.depth and t == 'tr':
            self.row = []
        elif self.depth and t in ('td', 'th'):
            self.cell = []

    def handle_endtag(self, t):
        if t == 'table':
            self.depth = 0
        elif self.depth and t == 'tr' and self.row is not None:
            self.tables[-1].append(self.row); self.row = None
        elif self.depth and t in ('td', 'th') and self.cell is not None and self.row is not None:
            self.row.append(''.join(self.cell).strip()); self.cell = None

    def handle_data(self, d):
        if self.cell is not None:
            self.cell.append(d)


def table(url):
    p = Tables(); p.feed(get(url)); return p.tables[0]


def yahoo(sym):
    return sym.strip().replace('.', '-')


def membership():
    current = table('https://en.wikipedia.org/wiki/List_of_S%26P_500_companies')
    head = current[0]
    rows = [dict(zip(head, r)) for r in current[1:] if len(r) >= 4]
    now = {yahoo(r['Symbol']) for r in rows}
    tags = {yahoo(r['Symbol']): {'sector': r['GICS Sector'], 'sub': r['GICS Sub-Industry']} for r in rows}
    changes = []
    for r in table('https://en.wikipedia.org/wiki/Historical_components_of_the_S%26P_500')[2:]:
        if len(r) < 5:
            continue
        try:
            day = dt.datetime.strptime(re.sub(r'\[.*?\]', '', r[0]).strip(), '%B %d, %Y').date()
        except ValueError:
            continue
        changes.append((day.isoformat(), yahoo(r[1]) if r[1] else None, yahoo(r[3]) if r[3] else None))
    changes.sort(key=lambda c: c[0], reverse=True)
    return sorted(now), changes, tags


def fetch_bars(sym, path):
    p1 = int(dt.datetime(FROM.year, FROM.month, FROM.day, tzinfo=dt.timezone.utc).timestamp())
    url = f'https://query1.finance.yahoo.com/v8/finance/chart/{sym}?period1={p1}&period2=1900000000&interval=1d'
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0 Safari/537.36'})
    res = json.loads(urllib.request.urlopen(req, timeout=30).read())['chart']['result'][0]
    q = res['indicators']['quote'][0]
    off = res['meta'].get('gmtoffset', 0)
    rows = []
    for t, o, h, l, c, v in zip(res['timestamp'], q['open'], q['high'], q['low'], q['close'], q['volume']):
        if None in (o, h, l, c):
            continue
        rows.append((dt.datetime.fromtimestamp(t + off, dt.timezone.utc).date().isoformat(), o, h, l, c, v or 0))
    if len(rows) < 60:
        raise ValueError('too little history')
    with open(path, 'w', newline='') as f:
        w = csv.writer(f); w.writerow(['date', 'open', 'high', 'low', 'close', 'volume']); w.writerows(rows)


def main():
    os.makedirs(BARS, exist_ok=True)
    now, changes, tags = membership()
    since = '2019-01-01'
    ever = set(now) | {a for d, a, r in changes if d >= since and a} | {r for d, a, r in changes if d >= since and r}
    sys.path.insert(0, HERE)
    import harness
    extra = set(harness.universe('full')) | set(harness.SECTOR_ETF_IDS) | {'SPY', 'QQQ'}
    live = json.load(open(os.path.join(HERE, '..', 'config', 'extra_universe.json')))
    extra |= {e['symbol'] for e in live if e['market'] == 'US'}
    todo = sorted(ever | extra)
    missing = []
    for i, s in enumerate(todo):
        path = os.path.join(BARS, f'{s}.csv')
        if os.path.exists(path):
            continue
        for attempt in range(3):
            try:
                fetch_bars(s, path); break
            except Exception as e:
                if getattr(e, 'code', None) == 429 and attempt < 2:
                    time.sleep(20); continue
                missing.append(s); break
        time.sleep(0.15)
        if i % 100 == 0:
            print(f'{i}/{len(todo)}', flush=True)
    json.dump({'fetched': dt.date.today().isoformat(), 'now': now, 'changes': changes, 'tags': tags, 'missing': missing},
              open(os.path.join(OUT, 'membership.json'), 'w'))
    print(f'members now {len(now)}, changes since {since}: {sum(d >= since for d, _, _ in changes)}, names ever in the index since then {len(ever)}')
    print(f'no price history for {len(missing)} of {len(todo)} symbols; index members without data: {len(set(missing) & ever)} of {len(ever)}')
    print('missing:', ' '.join(missing))


if __name__ == '__main__':
    main()

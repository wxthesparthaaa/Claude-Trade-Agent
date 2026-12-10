"""
Data for the "Stock analysis" tab: search and a one-stock read-out for US, Singapore, Hong Kong and Australian listings,
laid out as the beginner cheat sheet (price and % change, open / high / low, candles, EMA 20 / 50, volume, market cap,
P/E and EPS, 52-week range, dividend yield).

Source: Yahoo Finance's public endpoints (no key). The chart endpoint gives a year of daily bars and works without a
session; the quote endpoint (market cap, P/E, EPS, dividend yield, average volume) needs a cookie + crumb, fetched once
and cached. If the quote call fails the page still shows everything the bars give. Display only: nothing here feeds
the trading bot. fetch_* functions touch the network; everything else is pure and unit-tested.
"""
import http.cookiejar
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Dict, List, Optional

BASE = "https://query1.finance.yahoo.com"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; trading-dashboard)"}

MARKETS = {"US": "United States", "SG": "Singapore", "HK": "Hong Kong", "AU": "Australia"}
SUFFIX = {"SG": ".SI", "HK": ".HK", "AU": ".AX"}
# Yahoo exchange codes per market (OTC "PNK" left out on purpose: thin, often foreign duplicates)
EXCHANGES = {
    "US": {"NMS", "NGM", "NCM", "NYQ", "ASE", "PCX", "BTS", "NAS", "NYS", "CXI"},
    "SG": {"SES"},
    "HK": {"HKG"},
    "AU": {"ASX"},
}
CANDLE_DAYS = 126          # ~6 months of candles on the chart
CACHE_SECONDS = 60


def market_of(symbol: str) -> str:
    s = symbol.upper()
    for market, suffix in SUFFIX.items():
        if s.endswith(suffix):
            return market
    return "US"


def normalize_symbol(text: str, market: Optional[str] = None) -> Optional[str]:
    """A typed ticker in Yahoo form, or None if it doesn't look like one. Accepts Yahoo form (D05.SI, 0700.HK, BHP.AX),
    Tiger's HK form (00700) and a bare code plus a market (D05 + SG, 700 + HK, BHP + AU)."""
    t = text.strip().upper()
    if not t or not re.fullmatch(r"[A-Z0-9.\-^]{1,12}", t):
        return None
    if any(t.endswith(sfx) for sfx in SUFFIX.values()):
        return t
    if t.isdigit() and (market in (None, "HK")) and len(t) <= 5:
        return f"{int(t):04d}.HK"                     # HK codes: 0700.HK (Tiger writes 00700)
    if market in SUFFIX:
        return t + SUFFIX[market]
    return t


def parse_search(payload: dict, market: Optional[str] = None, limit: int = 8) -> List[dict]:
    """Yahoo search results -> [{symbol, name, exchange, market, type}] for the four markets only."""
    out = []
    for q in (payload or {}).get("quotes", []):
        exchange = q.get("exchange")
        found = next((m for m, codes in EXCHANGES.items() if exchange in codes), None)
        if found is None or (market and found != market) or q.get("quoteType") not in ("EQUITY", "ETF"):
            continue
        out.append({"symbol": q["symbol"], "name": q.get("longname") or q.get("shortname") or q["symbol"],
                    "exchange": q.get("exchDisp") or exchange, "market": found, "type": q.get("quoteType")})
        if len(out) >= limit:
            break
    return out


def ema(values: List[float], span: int) -> List[Optional[float]]:
    """Exponential moving average, seeded with the first value (as most charting apps do); None before `span` values."""
    k = 2 / (span + 1)
    out, current = [], None
    for i, v in enumerate(values):
        current = v if current is None else v * k + current * (1 - k)
        out.append(current if i >= span - 1 else None)
    return out


def _position(v, lo, hi):
    """Where v sits between lo and hi, clamped to 0..1 (for the range bars)."""
    return 0.5 if hi <= lo else min(max((v - lo) / (hi - lo), 0.0), 1.0)


def _pct(a, b):
    return (a - b) / b if a is not None and b else None


def build_analysis(chart: dict, quote: Optional[dict] = None) -> dict:
    """Pure. Yahoo chart payload (1y of daily bars) + optional quote payload -> everything the page shows."""
    result = chart["chart"]["result"][0]
    meta = result["meta"]
    q = result["indicators"]["quote"][0]
    tz = meta.get("exchangeTimezoneName")
    bars = []
    for ts, o, h, lo, c, v in zip(result.get("timestamp", []), q["open"], q["high"], q["low"], q["close"], q["volume"]):
        if None in (o, h, lo, c):
            continue
        day = datetime.fromtimestamp(ts + int(meta.get("gmtoffset", 0)), tz=timezone.utc).date().isoformat()
        bars.append({"date": day, "open": o, "high": h, "low": lo, "close": c, "volume": v or 0})
    if not bars:
        raise ValueError("no price history for this symbol")
    quote = quote or {}

    closes = [b["close"] for b in bars]
    e20, e50 = ema(closes, 20), ema(closes, 50)
    last = bars[-1]
    price = meta.get("regularMarketPrice") or last["close"]
    prev_close = quote.get("regularMarketPreviousClose") or (bars[-2]["close"] if len(bars) > 1 else None)
    open_ = quote.get("regularMarketOpen") or last["open"]
    high = max(meta.get("regularMarketDayHigh") or last["high"], price)
    low = min(meta.get("regularMarketDayLow") or last["low"], price)
    volume = meta.get("regularMarketVolume") or last["volume"]
    recent = [b["volume"] for b in bars[-64:-1]] or [volume]
    avg_volume = quote.get("averageDailyVolume3Month") or sum(recent) / len(recent)
    hi52 = meta.get("fiftyTwoWeekHigh") or max(b["high"] for b in bars)
    lo52 = meta.get("fiftyTwoWeekLow") or min(b["low"] for b in bars)
    eps = quote.get("epsTrailingTwelveMonths")
    pe = quote.get("trailingPE")
    if pe is None and eps and eps > 0:
        pe = price / eps
    dy = quote.get("dividendYield")
    div_yield = dy / 100 if dy is not None else quote.get("trailingAnnualDividendYield")

    shown = bars[-CANDLE_DAYS:]
    n = len(shown)
    a = {
        "symbol": meta.get("symbol"),
        "name": quote.get("longName") or meta.get("longName") or meta.get("shortName") or meta.get("symbol"),
        "exchange": meta.get("fullExchangeName") or meta.get("exchangeName"),
        "market": market_of(meta.get("symbol") or ""),
        "currency": meta.get("currency") or "",
        "as_of": last["date"],
        "timezone": tz,
        "price": price,
        "change": price - prev_close if prev_close else None,
        "change_pct": _pct(price, prev_close),
        "open": open_, "high": high, "low": low, "prev_close": prev_close,
        "gap_pct": _pct(open_, prev_close),
        "day_pos_open": _position(open_, low, high), "day_pos_now": _position(price, low, high),
        "volume": volume, "avg_volume": avg_volume,
        "volume_ratio": volume / avg_volume if avg_volume else None,
        "ema20": e20[-1], "ema50": e50[-1],
        "market_cap": quote.get("marketCap"), "eps": eps, "pe": pe, "div_yield": div_yield,
        "high_52w": hi52, "low_52w": lo52,
        "range_52w_pos": (price - lo52) / (hi52 - lo52) if hi52 > lo52 else None,
        "below_high_pct": _pct(price, hi52),
        "has_fundamentals": bool(quote),
        "chart": {
            "dates": [b["date"] for b in shown],
            "ohlc": [[b["open"], b["high"], b["low"], b["close"]] for b in shown],
            "volume": [b["volume"] for b in shown],
            "ema20": [round(x, 4) if x is not None else None for x in e20[-n:]],
            "ema50": [round(x, 4) if x is not None else None for x in e50[-n:]],
            "avg_volume": avg_volume,
        },
    }
    a["candle"] = _candle_read(last if last["date"] == a["as_of"] else bars[-1])
    a["trend"], a["cross"] = _trend_read(price, e20, e50)
    a["readings"] = readings(a)
    return a


def _candle_read(bar: dict) -> dict:
    body = abs(bar["close"] - bar["open"])
    rng = bar["high"] - bar["low"] or 1e-9
    upper = bar["high"] - max(bar["open"], bar["close"])
    lower = min(bar["open"], bar["close"]) - bar["low"]
    out = {"colour": "green" if bar["close"] >= bar["open"] else "red", "wick": None}
    if lower > max(2 * body, 0.35 * rng):
        out["wick"] = "lower"
    elif upper > max(2 * body, 0.35 * rng):
        out["wick"] = "upper"
    return out


def _trend_read(price, e20, e50):
    a, b = e20[-1], e50[-1]
    if a is None or b is None:
        return "unknown", None
    if price > a and price > b:
        trend = "up"
    elif price < a and price < b:
        trend = "down"
    else:
        trend = "mixed"
    cross = None
    for i in range(1, min(11, len(e20))):
        x0, y0, x1, y1 = e20[-i - 1], e50[-i - 1], e20[-i], e50[-i]
        if None in (x0, y0, x1, y1):
            break
        if x0 <= y0 and x1 > y1:
            cross = {"direction": "up", "days_ago": i - 1}
            break
        if x0 >= y0 and x1 < y1:
            cross = {"direction": "down", "days_ago": i - 1}
            break
    return trend, cross


def _num(v, digits=2):
    return f"{v:,.{digits}f}"


def _signed_pct(v):
    return f"{'+' if v >= 0 else '−'}{abs(v) * 100:.2f}%"


def big_number(v: Optional[float]) -> str:
    if v is None:
        return "--"
    for size, unit in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(v) >= size:
            return f"{v / size:,.2f}{unit}"
    return f"{v:,.0f}"


def readings(a: dict) -> Dict[str, str]:
    """One plain-English line per cheat-sheet point. Describes what the numbers say, never what to do."""
    ccy = a["currency"]
    r = {}
    if a["change_pct"] is not None:
        r["price"] = (f"{'Up' if a['change'] >= 0 else 'Down'} {_num(abs(a['change']))} {ccy} "
                      f"({_signed_pct(a['change_pct'])}) on yesterday's close of {_num(a['prev_close'])}.")
    if a["gap_pct"] is not None:
        gap = a["gap_pct"]
        where = ("near the day's high" if a["high"] - a["price"] < 0.25 * (a["high"] - a["low"] or 1)
                 else "near the day's low" if a["price"] - a["low"] < 0.25 * (a["high"] - a["low"] or 1)
                 else "mid-range")
        opened = ("opened about level with yesterday's close" if abs(gap) < 0.003
                  else f"opened {'above' if gap > 0 else 'below'} yesterday's close ({_signed_pct(gap)})")
        r["range"] = f"It {opened} and is trading {where} today."
    c = a["candle"]
    candle = "Today's candle is green (closing above its open)" if c["colour"] == "green" else "Today's candle is red (below its open)"
    if c["wick"] == "lower":
        candle += "; a long lower wick: it went lower and got pushed back up."
    elif c["wick"] == "upper":
        candle += "; a long upper wick: it went higher and got pushed back down."
    else:
        candle += "."
    r["candles"] = candle
    trend = {"up": "Price is above both EMAs: an uptrend.", "down": "Price is below both EMAs: a downtrend.",
             "mixed": "Price is between the EMAs: no clear trend.", "unknown": "Not enough history for the EMAs yet."}[a["trend"]]
    if a["cross"]:
        when = "today" if a["cross"]["days_ago"] == 0 else f"{a['cross']['days_ago']} day(s) ago"
        trend += (f" The EMA 20 crossed {'above' if a['cross']['direction'] == 'up' else 'below'} the EMA 50 {when}, "
                  f"a common sign momentum is turning {'up' if a['cross']['direction'] == 'up' else 'down'}.")
    r["ema"] = trend
    if a["volume_ratio"] is not None:
        ratio = a["volume_ratio"]
        vol = f"{big_number(a['volume'])} shares today, {ratio:.1f}x the {big_number(a['avg_volume'])} average."
        if a["change_pct"] is not None and abs(a["change_pct"]) >= 0.02:
            if ratio >= 1.5:
                vol += " A big move on high volume: lots of buyers or sellers agree."
            elif ratio < 1:
                vol += " A big move on below-average volume, which is weaker."
        r["volume"] = vol
    if a["market_cap"]:
        r["market_cap"] = f"The whole company is priced at {big_number(a['market_cap'])} {ccy} (price × shares)."
    if a["eps"] is not None:
        if a["eps"] <= 0:
            r["pe"] = f"It lost {_num(abs(a['eps']))} {ccy} per share over the last 12 months, so there is no P/E."
        elif a["pe"]:
            r["pe"] = (f"Investors pay about {a['pe']:.1f} {ccy} for every 1 {ccy} of yearly profit "
                       f"(EPS {_num(a['eps'])}). Compare with similar companies.")
    if a["range_52w_pos"] is not None:
        r["range_52w"] = (f"{a['range_52w_pos'] * 100:.0f}% of the way from its 1-year low to its high, "
                          f"{abs(a['below_high_pct']) * 100:.0f}% below the high.")
    if a["has_fundamentals"]:
        r["dividend"] = (f"Pays about {a['div_yield'] * 100:.2f}% a year in dividends at this price."
                         if a["div_yield"] else "Pays no regular dividend.")
    return r


# ---------------- network ----------------
_session = {"opener": None, "crumb": None, "at": 0.0}
_cache: Dict[str, tuple] = {}


def _get(url: str, opener=None, timeout: int = 12) -> dict:
    req = urllib.request.Request(url, headers=HEADERS)
    with (opener or urllib.request.build_opener()).open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _crumb_opener():
    if _session["opener"] is None or time.time() - _session["at"] > 3600:
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        try:
            opener.open(urllib.request.Request("https://fc.yahoo.com", headers=HEADERS), timeout=10)
        except Exception:
            pass   # the cookie is set even though this answers 404
        req = urllib.request.Request(f"{BASE}/v1/test/getcrumb", headers=HEADERS)
        with opener.open(req, timeout=10) as r:
            crumb = r.read().decode("utf-8").strip()
        _session.update(opener=opener, crumb=crumb, at=time.time())
    return _session["opener"], _session["crumb"]


def fetch_search(text: str) -> dict:
    query = urllib.parse.urlencode({"q": text, "quotesCount": 15, "newsCount": 0})
    return _get(f"{BASE}/v1/finance/search?{query}")


def fetch_chart(symbol: str) -> dict:
    return _get(f"{BASE}/v8/finance/chart/{urllib.parse.quote(symbol)}?range=1y&interval=1d")


def fetch_quote(symbol: str) -> Optional[dict]:
    """Market cap / P/E / EPS / dividend yield. None if Yahoo refuses (the page then shows bar data only)."""
    try:
        opener, crumb = _crumb_opener()
        query = urllib.parse.urlencode({"symbols": symbol, "crumb": crumb})
        rows = _get(f"{BASE}/v7/finance/quote?{query}", opener)["quoteResponse"]["result"]
        return rows[0] if rows else None
    except Exception as e:
        _session["opener"] = None
        print(f"Yahoo quote unavailable for {symbol}: {type(e).__name__}: {e}")
        return None


def analyse(symbol: str) -> dict:
    """Network + build, cached for a minute so a refresh doesn't hammer Yahoo."""
    hit = _cache.get(symbol)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    result = build_analysis(fetch_chart(symbol), fetch_quote(symbol))
    _cache[symbol] = (time.time(), result)
    return result

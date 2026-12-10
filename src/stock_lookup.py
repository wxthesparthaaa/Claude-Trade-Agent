"""
Data for the "Stock analysis" tab: search and a one-stock read-out for US, Singapore, Hong Kong and Australian listings,
laid out as the beginner cheat sheet (price and % change, open / high / low, candles, EMA 20 / 50, volume, market cap,
P/E and EPS, 52-week range, dividend yield).

Source: Yahoo Finance's public endpoints (no key). The chart endpoint gives five years of daily bars and works without a
session; the quote endpoint (market cap, P/E, EPS, dividend yield, average volume) needs a cookie + crumb, fetched once
and cached. If the quote call fails the page still shows everything the bars give. Display only: nothing here feeds
the trading bot. fetch_* functions touch the network; everything else is pure and unit-tested.
"""
import http.cookiejar
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Dict, List, Optional

BASE = "https://query1.finance.yahoo.com"
# A normal browser identity: Yahoo answers HTTP 429 to the cookie/crumb endpoints for non-browser user agents from cloud hosts
# (seen on Render 2026-12-10), while the plain chart endpoint is lenient.
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json,text/html;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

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
FORECAST_HISTORY_DAYS = 504   # ~2 years of closes behind the analyst forecast fan
HORIZONS = ((63, "3 months"), (126, "6 months"), (252, "12 months"))
SEARCH_DAYS = 504          # how far ahead the "how long did it take" search looks (~2 years)
RATING_LABELS = (("strongBuy", "Strong buy"), ("buy", "Buy"), ("hold", "Hold"), ("sell", "Sell"), ("strongSell", "Strong sell"))
CACHE_SECONDS = 60
SLOW_CACHE_SECONDS = 6 * 3600   # analyst targets / market cap change slowly: ask Yahoo for them at most every 6 hours per symbol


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


def _raw(v):
    return v.get("raw") if isinstance(v, dict) else v


def analyst_view(summary: Optional[dict], price: float) -> Optional[dict]:
    """Analysts' 12-month price targets and their buy/hold/sell counts (Yahoo quoteSummary financialData +
    recommendationTrend). None when there is no coverage (ETFs, small caps)."""
    if not summary:
        return None
    fd = summary.get("financialData") or {}
    n = _raw(fd.get("numberOfAnalystOpinions"))
    mean = _raw(fd.get("targetMeanPrice"))
    out = None
    if mean and n:
        targets = {}
        for key, field_ in (("high", "targetHighPrice"), ("mean", "targetMeanPrice"), ("median", "targetMedianPrice"), ("low", "targetLowPrice")):
            v = _raw(fd.get(field_))
            if v:
                targets[key] = {"price": v, "pct": (v - price) / price}
        out = {"analysts": int(n), "targets": targets}
    trend = ((summary.get("recommendationTrend") or {}).get("trend") or [])
    now = next((t for t in trend if t.get("period") == "0m"), trend[0] if trend else None)
    if now:
        counts = [(label, int(now.get(key) or 0)) for key, label in RATING_LABELS]
        total = sum(c for _, c in counts)
        if total:
            score = _raw(fd.get("recommendationMean"))
            if score is None:
                score = sum((i + 1) * c for i, (_, c) in enumerate(counts)) / total
            verdict = ("Strong buy" if score < 1.5 else "Buy" if score < 2.5 else "Hold" if score < 3.5
                       else "Sell" if score < 4.5 else "Strong sell")
            out = out or {"analysts": None, "targets": {}}
            out["rating"] = {"counts": counts, "total": total, "score": score, "verdict": verdict,
                             "needle": gauge_point(score, 62)}
    return out


def gauge_point(score: float, radius: float, cx: float = 100, cy: float = 100) -> dict:
    """Needle tip on a half-circle gauge: 5 (strong sell) at the left end, 1 (strong buy) at the right."""
    import math
    theta = math.pi * (min(max(score, 1), 5) - 1) / 4
    return {"x": round(cx + radius * math.cos(theta), 2), "y": round(cy - radius * math.sin(theta), 2)}


def gauge_arcs(radius: float = 80, cx: float = 100, cy: float = 100, gap_deg: float = 4) -> List[str]:
    """SVG path data for the gauge's five segments, left (strong sell) to right (strong buy)."""
    import math
    paths = []
    for i in range(5):
        a0 = math.radians(180 - i * 36 - gap_deg / 2 * (i > 0))
        a1 = math.radians(180 - (i + 1) * 36 + gap_deg / 2 * (i < 4))
        x0, y0 = cx + radius * math.cos(a0), cy - radius * math.sin(a0)
        x1, y1 = cx + radius * math.cos(a1), cy - radius * math.sin(a1)
        paths.append(f"M {x0:.2f} {y0:.2f} A {radius} {radius} 0 0 1 {x1:.2f} {y1:.2f}")
    return paths


def own_forecast(closes: List[float], price: float, max_years: int = 5) -> Optional[dict]:
    """A 12-month range from the stock's own history, for when analysts' targets are unavailable: every overlapping
    12-month return over the last `max_years` years (needs 2+), low / middle / high = the 5th / 50th / 95th percentile.
    Walk-forward check (research/own_forecast_check.py, 21 US/SG/HK/AU stocks, ~7,000 tests): the real price a year later
    landed inside the range 75% of the time; the middle was no closer than assuming no change."""
    hist = closes[-(max_years * 252 + 1):]
    if len(hist) < 2 * 252 + 1:
        return None
    returns = sorted(hist[i + 252] / hist[i] - 1 for i in range(len(hist) - 252))

    def pct(q):
        k = (len(returns) - 1) * q
        lo, hi = int(k), min(int(k) + 1, len(returns) - 1)
        return returns[lo] + (returns[hi] - returns[lo]) * (k - lo)
    targets = {key: {"price": price * (1 + pct(q)), "pct": pct(q)} for key, q in (("high", 0.95), ("mean", 0.50), ("low", 0.05))}
    return {"targets": targets, "years": (len(hist) - 1) / 252}


# The growth bot's own gate (portfolio_profiles.GROWTH_PROFILE + stock_signal.composite_score defaults): score = 0.6 x momentum
# (126 trading days, skipping the last 21) + 0.3 x trailing dividend yield, confidence = sigmoid(score / 0.15). It buys at 70%+
# and watches at 60-70% (config/scan_settings.json). Sector and news tilts (+-0.1 each, universe names only) are left out here.
BOT_SCALE, BOT_BUY, BOT_WATCH = 0.15, 70.0, 60.0
CONFIDENCE_LEVELS = ((BOT_BUY, "Strong buy", "the bot would buy it"), (BOT_WATCH, "Buy", "on the bot's watch list"),
                     (100 - BOT_WATCH, "Hold", "no strong signal either way"), (100 - BOT_BUY, "Sell", "momentum is fading"),
                     (-1, "Strong sell", "momentum is clearly down"))


def bot_confidence(closes: List[float], div_yield: Optional[float]) -> Optional[dict]:
    """The bot's 0-100% confidence for this stock, mapped to strong sell .. strong buy with its own 70 / 60 thresholds
    (mirrored at 40 / 30 below). None without 127 closes."""
    import math
    if len(closes) < 127 or closes[-127] <= 0:
        return None
    momentum = closes[-22] / closes[-127] - 1
    score = 0.6 * momentum + 0.3 * (div_yield or 0.0)
    confidence = round(100 / (1 + math.exp(-score / BOT_SCALE)), 1)   # rounded like confidence.score_to_confidence, before the thresholds
    label, meaning = next((lab, why) for cut, lab, why in CONFIDENCE_LEVELS if confidence >= cut)
    return {"confidence": confidence, "momentum": momentum, "verdict": label, "meaning": meaning,
            "needle": gauge_point(5 - 4 * confidence / 100, 62)}


def time_to_target(closes: List[float], move: float) -> dict:
    """How often, and how fast, this stock has made a move of `move` (e.g. +0.74 or -0.20) before: for every day in its
    history, did the close later reach that day's close x (1 + move), and after how many trading days. Rates per
    horizon only count start days with that much history after them. Past behaviour, not a prediction."""
    n = len(closes)
    first_hit = []
    for i in range(n - 1):
        level = closes[i] * (1 + move)
        hit = None
        for j in range(i + 1, min(n, i + 1 + SEARCH_DAYS)):
            if (closes[j] >= level) if move >= 0 else (closes[j] <= level):
                hit = j - i
                break
        first_hit.append(hit)
    rates = []
    for days, label in HORIZONS:
        eligible = [h for i, h in enumerate(first_hit) if i + days < n]
        rates.append({"days": days, "label": label, "starts": len(eligible),
                      "rate": (sum(1 for h in eligible if h is not None and h <= days) / len(eligible)) if eligible else None})
    hits = sorted(h for h in first_hit if h is not None)
    median_days = hits[len(hits) // 2] if hits else None
    return {"move": move, "rates": rates, "median_days": median_days, "hits": len(hits), "starts": len(first_hit)}


def pace_estimate(closes: List[float], move: float) -> Optional[dict]:
    """Months to make `move` at the stock's own average pace over the history given (compound annual rate). None when the
    pace runs the other way (a rising target on a stock that has fallen over the period, or vice versa)."""
    if len(closes) < 252 or closes[0] <= 0:
        return None
    years = (len(closes) - 1) / 252
    cagr = (closes[-1] / closes[0]) ** (1 / years) - 1
    if move == 0 or cagr == 0 or (move > 0) != (cagr > 0) or 1 + move <= 0:
        return {"cagr": cagr, "years": years, "months": None}
    import math
    months = 12 * math.log(1 + move) / math.log(1 + cagr)
    return {"cagr": cagr, "years": years, "months": months}


def months_label(m: Optional[float]) -> str:
    if m is None:
        return "--"
    if m < 1:
        return "under a month"
    if m < 24:
        return f"about {round(m)} month{'s' if round(m) != 1 else ''}"
    return f"about {m / 12:.1f} years"


def build_analysis(chart: dict, quote: Optional[dict] = None, summary: Optional[dict] = None) -> dict:
    """Pure. Yahoo chart payload (daily bars, up to 5y) + optional quote and quoteSummary payloads -> everything the page shows."""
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
    year = bars[-252:]
    hi52 = meta.get("fiftyTwoWeekHigh") or max(b["high"] for b in year)
    lo52 = meta.get("fiftyTwoWeekLow") or min(b["low"] for b in year)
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
    history = bars[-FORECAST_HISTORY_DAYS:]
    a["forecast_chart"] = {"dates": [b["date"] for b in history], "closes": [round(b["close"], 4) for b in history]}
    a["forecast_years"] = len(closes) / 252
    a["analyst"] = analyst_view(summary, price)
    a["bot"] = bot_confidence(closes, div_yield)
    a["own"] = own_forecast(closes, price)
    use_analysts = bool(a["analyst"] and a["analyst"]["targets"])
    a["forecast_source"] = "analysts" if use_analysts else ("own" if a["own"] else None)
    a["targets"] = a["analyst"]["targets"] if use_analysts else (a["own"]["targets"] if a["own"] else {})
    labels = ((("high", "Highest target"), ("mean", "Average target"), ("low", "Lowest target")) if use_analysts else
              (("high", "Top of range"), ("mean", "Middle"), ("low", "Bottom of range")))
    a["reach"] = []
    if a["targets"]:
        for key, label in labels:
            t = a["targets"].get(key)
            if not t or abs(t["pct"]) < 0.005:
                continue
            base = time_to_target(closes, t["pct"])
            a["reach"].append({"key": key, "label": label, "price": t["price"], "pct": t["pct"],
                               "history": base, "pace": pace_estimate(closes, t["pct"]),
                               "reading": reach_reading(t["pct"], base, pace_estimate(closes, t["pct"]), len(closes))})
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


def reach_reading(move: float, base: dict, pace: Optional[dict], n_days: int) -> str:
    """One plain-English line on when a target has historically been reachable."""
    years = n_days / 252
    within = next((r for r in base["rates"] if r["days"] == 252), None)
    direction = "rise" if move >= 0 else "fall"
    size = f"{abs(move) * 100:.0f}%"
    if within is None or within["rate"] is None:
        return f"Not enough history ({years:.1f} years) to judge how long a {size} {direction} takes."
    parts = []
    if within["rate"] == 0:
        parts.append(f"In the last {years:.1f} years this stock never made a {size} {direction} within 12 months")
    else:
        typical = months_label(base["median_days"] / 21) if base["median_days"] else "--"
        parts.append(f"In the last {years:.1f} years a {size} {direction} came within 12 months "
                     f"{within['rate'] * 100:.0f}% of the time; when it happened (within 2 years), it typically took {typical}")
    if pace and pace["months"] is not None:
        parts.append(f"at its {pace['years']:.0f}-year average pace ({pace['cagr'] * 100:+.0f}% a year) it would take {months_label(pace['months'])}")
    elif pace:
        parts.append(f"its {pace['years']:.0f}-year average pace ({pace['cagr'] * 100:+.0f}% a year) runs the other way")
    return "; ".join(parts) + "."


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
last_errors: Dict[str, str] = {}   # symbol -> why the cookie-based data (market cap, P/E, analysts) didn't load, for the page
_cache: Dict[str, tuple] = {}


try:   # connects like a real Chrome (TLS + HTTP/2): Yahoo rate-limits plain Python clients on cloud hosts such as Render
    from curl_cffi import requests as _chrome
except ImportError:    # pragma: no cover - the urllib path below still works from home connections
    _chrome = None


class HttpStatus(Exception):
    def __init__(self, code: int, url: str):
        super().__init__(f"HTTP {code} for {url.split('?')[0]}")
        self.code = code


def _get(url: str, opener=None, timeout: int = 12) -> dict:
    if _chrome is not None and isinstance(opener, _chrome.Session):
        r = opener.get(url, timeout=timeout)
        if r.status_code >= 400:
            raise HttpStatus(r.status_code, url)
        return r.json()
    req = urllib.request.Request(url, headers=HEADERS)
    with (opener or urllib.request.build_opener()).open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


class StepError(Exception):
    """Which part of Yahoo's cookie -> crumb -> data sequence failed, for the page's note."""
    def __init__(self, step: str, cause: Exception):
        super().__init__(f"{step}: {cause}")
        self.step, self.code = step, getattr(cause, "code", None)


def _with_retry(fn, attempts: int = 2, pause: float = 1.5):
    for i in range(attempts):
        try:
            return fn()
        except (urllib.error.HTTPError, HttpStatus) as e:
            if e.code != 429 or i == attempts - 1:
                raise
            time.sleep(pause)


def _chrome_session():
    """Cookie + crumb through curl_cffi's Chrome impersonation."""
    session = _chrome.Session(impersonate="chrome")
    try:
        session.get("https://fc.yahoo.com", timeout=10)          # answers 404, but sets the cookie
    except Exception as e:
        raise StepError("cookie", e)

    def crumb():
        r = session.get(f"{BASE}/v1/test/getcrumb", timeout=10)
        if r.status_code >= 400:
            raise HttpStatus(r.status_code, f"{BASE}/v1/test/getcrumb")
        return r.text.strip()
    try:
        value = _with_retry(crumb)
    except Exception as e:
        raise StepError("crumb", e)
    if not value or "<" in value:
        raise StepError("crumb", Exception("Yahoo returned no crumb"))
    return session, value


def _crumb_opener():
    if _session["opener"] is None or time.time() - _session["at"] > 3600:
        if _chrome is not None:
            session, value = _chrome_session()
            _session.update(opener=session, crumb=value, at=time.time())
            return session, value
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        try:
            opener.open(urllib.request.Request("https://fc.yahoo.com", headers=HEADERS), timeout=10)
        except urllib.error.HTTPError:
            pass   # answers 404, but the cookie is set
        except Exception as e:
            raise StepError("cookie", e)
        if not any(c.name.startswith("A") for c in jar):
            raise StepError("cookie", Exception("Yahoo set no session cookie"))

        def crumb():
            with opener.open(urllib.request.Request(f"{BASE}/v1/test/getcrumb", headers=HEADERS), timeout=10) as r:
                return r.read().decode("utf-8").strip()
        try:
            value = _with_retry(crumb)
        except Exception as e:
            raise StepError("crumb", e)
        _session.update(opener=opener, crumb=value, at=time.time())
    return _session["opener"], _session["crumb"]


def _describe(e: Exception) -> str:
    code = getattr(e, "code", None)
    step = f" at the {e.step} step" if isinstance(e, StepError) else ""
    via = ", Chrome-style connection" if _chrome is not None else ", basic connection"
    return f"Yahoo answered HTTP {code}{step}{via}" if code else f"{type(e).__name__}{step}{via}: {str(e)[:120]}"


def fetch_search(text: str) -> dict:
    query = urllib.parse.urlencode({"q": text, "quotesCount": 15, "newsCount": 0})
    return _get(f"{BASE}/v1/finance/search?{query}")


def fetch_chart(symbol: str) -> dict:
    return _get(f"{BASE}/v8/finance/chart/{urllib.parse.quote(symbol)}?range=5y&interval=1d")


def fetch_summary(symbol: str) -> Optional[dict]:
    """Analyst price targets and ratings. None when Yahoo has none (ETFs answer 404) or refuses."""
    try:
        opener, crumb = _crumb_opener()
        query = urllib.parse.urlencode({"modules": "financialData,recommendationTrend", "crumb": crumb})
        rows = _with_retry(lambda: _get(f"https://query2.finance.yahoo.com/v10/finance/quoteSummary/{urllib.parse.quote(symbol)}?{query}",
                                        opener))["quoteSummary"]["result"]
        return rows[0] if rows else None
    except Exception as e:
        if getattr(e, "code", None) != 404:          # 404 = no coverage (ETFs), not a failure
            last_errors.setdefault(symbol, _describe(e))
        print(f"Yahoo analyst data unavailable for {symbol}: {type(e).__name__}: {e}")
        return None


def fetch_quote(symbol: str) -> Optional[dict]:
    """Market cap / P/E / EPS / dividend yield. None if Yahoo refuses (the page then shows bar data only)."""
    try:
        opener, crumb = _crumb_opener()
        query = urllib.parse.urlencode({"symbols": symbol, "crumb": crumb})
        rows = _with_retry(lambda: _get(f"{BASE}/v7/finance/quote?{query}", opener))["quoteResponse"]["result"]
        return rows[0] if rows else None
    except Exception as e:
        _session["opener"] = None
        last_errors[symbol] = _describe(e)
        print(f"Yahoo quote unavailable for {symbol}: {type(e).__name__}: {e}")
        return None


FINNHUB = "https://finnhub.io/api/v1"


def finnhub_to_yahoo(recommendations: Optional[list], metric: Optional[dict], target: Optional[dict]):
    """Pure. Finnhub's free /stock/recommendation and /stock/metric replies (and /stock/price-target, a paid feature that
    may be missing) reshaped into the Yahoo quote / quoteSummary shapes build_analysis already reads. Returns (quote, summary);
    either may be None. Finnhub reports market cap in millions and yields in percent; there is no analyst count for targets,
    so the latest month's number of ratings stands in for it."""
    m = (metric or {}).get("metric") or {}
    quote = {}
    if m.get("marketCapitalization"):
        quote["marketCap"] = m["marketCapitalization"] * 1e6
    pe = m.get("peTTM") or m.get("peBasicExclExtraTTM")
    if pe:
        quote["trailingPE"] = pe
    eps = m.get("epsTTM") if m.get("epsTTM") is not None else m.get("epsBasicExclExtraItemsTTM")
    if eps is not None:
        quote["epsTrailingTwelveMonths"] = eps
    dy = m.get("currentDividendYieldTTM") if m.get("currentDividendYieldTTM") is not None else m.get("dividendYieldIndicatedAnnual")
    if dy is not None:
        quote["dividendYield"] = dy
    summary = {}
    latest = max(recommendations or [], key=lambda r: r.get("period") or "", default=None)
    total = 0
    if latest:
        row = {k: int(latest.get(k) or 0) for k in ("strongBuy", "buy", "hold", "sell", "strongSell")}
        total = sum(row.values())
        if total:
            summary["recommendationTrend"] = {"trend": [{"period": "0m", **row}]}
    if target and target.get("targetMean"):
        summary["financialData"] = {
            "targetMeanPrice": target["targetMean"], "targetMedianPrice": target.get("targetMedian"),
            "targetHighPrice": target.get("targetHigh"), "targetLowPrice": target.get("targetLow"),
            "numberOfAnalystOpinions": total or None,
        }
    return (quote or None), (summary or None)


def fetch_finnhub(symbol: str, api_key: str):
    """US listings only. Each call is independent: a refused paid endpoint (price targets on a free key) doesn't lose the rest."""
    def get(path):
        url = f"{FINNHUB}/{path}&token={urllib.parse.quote(api_key)}"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "options-agent"}), timeout=12) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:      # never log the URL: it carries the key
            print(f"Finnhub {path.split('?')[0]} unavailable for {symbol}: {type(e).__name__} {getattr(e, 'code', '')}")
            return None
    q = urllib.parse.quote(symbol)
    return finnhub_to_yahoo(get(f"stock/recommendation?symbol={q}"), get(f"stock/metric?symbol={q}&metric=all"),
                            get(f"stock/price-target?symbol={q}"))


_slow_cache: Dict[str, tuple] = {}
_sources: Dict[str, str] = {}   # symbol -> "Finnhub" when it filled what Yahoo refused


def _slow_data(symbol: str):
    """Quote + analyst payloads, cached for SLOW_CACHE_SECONDS once they load (failures are not cached)."""
    hit = _slow_cache.get(symbol)
    if hit and time.time() - hit[0] < SLOW_CACHE_SECONDS:
        return hit[1], hit[2]
    quote, summary = fetch_quote(symbol), fetch_summary(symbol)
    # Its own variable first: FINNHUB_API_KEY also switches on the bot's news tilt (10% of scores, never backtested)
    key = os.environ.get("FINNHUB_STOCK_ANALYSIS_KEY") or os.environ.get("FINNHUB_API_KEY")
    if key and market_of(symbol) == "US" and (quote is None or summary is None):
        f_quote, f_summary = fetch_finnhub(symbol, key)
        if (quote is None and f_quote) or (summary is None and f_summary):
            _sources[symbol] = "Finnhub"
        quote, summary = quote or f_quote, summary or f_summary
    if quote is not None or summary is not None:
        _slow_cache[symbol] = (time.time(), quote, summary)
    return quote, summary


def analyse(symbol: str) -> dict:
    """Network + build, cached for a minute so a refresh doesn't hammer Yahoo."""
    hit = _cache.get(symbol)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    last_errors.pop(symbol, None)
    quote, summary = _slow_data(symbol)
    result = build_analysis(fetch_chart(symbol), quote, summary)
    result["data_source"] = _sources.get(symbol, "Yahoo Finance")
    result["data_note"] = None if (quote and summary) or result["data_source"] == "Finnhub" else last_errors.get(symbol)
    _cache[symbol] = (time.time(), result)
    return result

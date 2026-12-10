"""
Run with:
    pytest tests/test_stock_lookup.py -v
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import stock_lookup as sl

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "yahoo_chart_ko.json")


def chart():
    with open(FIXTURE) as f:
        return json.load(f)


def bars_chart(closes, symbol="TEST", volumes=None):
    """A minimal chart payload with flat candles at the given closes."""
    n = len(closes)
    return {"chart": {"result": [{
        "meta": {"symbol": symbol, "currency": "USD", "regularMarketPrice": closes[-1], "gmtoffset": 0},
        "timestamp": [1_700_000_000 + 86400 * i for i in range(n)],
        "indicators": {"quote": [{"open": closes, "high": [c * 1.01 for c in closes], "low": [c * 0.99 for c in closes],
                                  "close": closes, "volume": volumes or [100] * n}]},
    }]}}


def test_normalize_symbol_handles_each_market_and_rejects_free_text():
    assert sl.normalize_symbol("nvda") == "NVDA"
    assert sl.normalize_symbol("d05", "SG") == "D05.SI"
    assert sl.normalize_symbol("00700") == "0700.HK" and sl.normalize_symbol("700", "HK") == "0700.HK"
    assert sl.normalize_symbol("bhp", "AU") == "BHP.AX" and sl.normalize_symbol("BHP.AX", "US") == "BHP.AX"
    assert sl.normalize_symbol("coca cola") is None and sl.normalize_symbol("") is None
    assert sl.market_of("D05.SI") == "SG" and sl.market_of("0700.HK") == "HK" and sl.market_of("KO") == "US"


def test_search_keeps_only_the_four_markets():
    payload = {"quotes": [
        {"symbol": "D05.SI", "exchange": "SES", "shortname": "DBS", "quoteType": "EQUITY", "exchDisp": "Singapore"},
        {"symbol": "DBSDY", "exchange": "PNK", "shortname": "DBS ADR", "quoteType": "EQUITY"},          # OTC: dropped
        {"symbol": "0700.HK", "exchange": "HKG", "longname": "Tencent", "quoteType": "EQUITY"},
        {"symbol": "X.L", "exchange": "LSE", "shortname": "London", "quoteType": "EQUITY"},             # London: dropped
        {"symbol": "BHP.AX", "exchange": "ASX", "shortname": "BHP", "quoteType": "EQUITY"},
        {"symbol": "^GSPC", "exchange": "SNP", "shortname": "S&P 500", "quoteType": "INDEX"},
    ]}
    assert [m["symbol"] for m in sl.parse_search(payload)] == ["D05.SI", "0700.HK", "BHP.AX"]
    assert [m["market"] for m in sl.parse_search(payload, market="HK")] == ["HK"]


def test_ema_matches_the_textbook_recursion():
    out = sl.ema([10.0, 11.0, 12.0, 13.0], 3)
    assert out[:2] == [None, None]
    k = 0.5
    assert abs(out[2] - ((11 * k + 10 * (1 - k)) * (1 - k) + 12 * k)) < 1e-12


def test_build_analysis_from_a_real_yahoo_payload():
    quote = {"regularMarketPreviousClose": 70.0, "regularMarketOpen": 70.5, "marketCap": 300e9, "trailingPE": 25.0,
             "epsTrailingTwelveMonths": 2.9, "dividendYield": 2.8, "averageDailyVolume3Month": 15e6, "longName": "The Coca-Cola Company"}
    a = sl.build_analysis(chart(), quote)
    assert a["symbol"] == "KO" and a["market"] == "US" and a["currency"] == "USD"
    assert a["name"] == "The Coca-Cola Company"
    assert len(a["chart"]["dates"]) == sl.CANDLE_DAYS == len(a["chart"]["ema50"])
    assert abs(a["div_yield"] - 0.028) < 1e-12 and a["pe"] == 25.0
    assert a["low_52w"] <= a["price"] <= a["high_52w"]
    for key in ("price", "range", "candles", "ema", "volume", "market_cap", "pe", "range_52w", "dividend"):
        assert a["readings"].get(key), key


def test_without_fundamentals_the_page_still_has_the_bar_based_points():
    a = sl.build_analysis(chart(), None)
    assert not a["has_fundamentals"] and a["market_cap"] is None
    assert "dividend" not in a["readings"] and "market_cap" not in a["readings"]
    assert a["readings"]["ema"] and a["readings"]["range_52w"]


def test_trend_reading_up_down_and_a_fresh_cross():
    rising = sl.build_analysis(bars_chart([100 + i for i in range(80)]))
    assert rising["trend"] == "up" and "uptrend" in rising["readings"]["ema"]
    falling = sl.build_analysis(bars_chart([200 - i for i in range(80)]))
    assert falling["trend"] == "down"
    turn = sl.build_analysis(bars_chart([200 - i for i in range(70)] + [130 + 8 * i for i in range(12)]))
    assert turn["cross"] and turn["cross"]["direction"] == "up" and "crossed above" in turn["readings"]["ema"]


def test_loss_making_company_has_no_pe_and_volume_reading_flags_a_big_move():
    closes = [100.0] * 70 + [110.0]
    a = sl.build_analysis(bars_chart(closes, volumes=[100] * 70 + [400]), {"epsTrailingTwelveMonths": -1.2, "dividendYield": 0})
    assert a["pe"] is None and "no P/E" in a["readings"]["pe"]
    assert "high volume" in a["readings"]["volume"]
    assert "no regular dividend" in a["readings"]["dividend"]


def test_big_number():
    assert sl.big_number(3.35e12) == "3.35T" and sl.big_number(184.4e9) == "184.40B" and sl.big_number(None) == "--"


SUMMARY = {
    "financialData": {"targetMeanPrice": {"raw": 120.0}, "targetMedianPrice": {"raw": 118.0}, "targetHighPrice": {"raw": 150.0},
                      "targetLowPrice": {"raw": 90.0}, "numberOfAnalystOpinions": {"raw": 30}, "recommendationMean": {"raw": 1.9}},
    "recommendationTrend": {"trend": [{"period": "-1m", "strongBuy": 1, "buy": 1, "hold": 1, "sell": 1, "strongSell": 1},
                                      {"period": "0m", "strongBuy": 10, "buy": 12, "hold": 6, "sell": 2, "strongSell": 0}]},
}


def test_analyst_view_reads_targets_and_this_months_ratings():
    v = sl.analyst_view(SUMMARY, price=100.0)
    assert v["analysts"] == 30
    assert v["targets"]["mean"]["price"] == 120.0 and abs(v["targets"]["mean"]["pct"] - 0.20) < 1e-12
    assert abs(v["targets"]["low"]["pct"] + 0.10) < 1e-12
    r = v["rating"]
    assert r["total"] == 30 and r["counts"][0] == ("Strong buy", 10) and r["verdict"] == "Buy"
    assert sl.analyst_view(None, 100.0) is None
    assert sl.analyst_view({"financialData": {}}, 100.0) is None          # an ETF: no coverage


def test_gauge_needle_points_right_for_strong_buy_and_left_for_strong_sell():
    assert sl.gauge_point(1, 50) == {"x": 150.0, "y": 100.0}
    assert sl.gauge_point(5, 50)["x"] == 50.0
    assert sl.gauge_point(3, 50) == {"x": 100.0, "y": 50.0}
    assert len(sl.gauge_arcs()) == 5


def test_time_to_target_counts_how_often_and_how_fast_a_move_happened():
    closes = [100.0 * 1.001 ** i for i in range(800)]           # +0.1% a day, steadily
    up = sl.time_to_target(closes, 0.10)                         # +10% takes ln(1.1)/ln(1.001) = 96 days
    rates = {r["days"]: r["rate"] for r in up["rates"]}
    assert rates[63] == 0 and rates[126] == 1 and rates[252] == 1
    assert up["median_days"] == 96
    down = sl.time_to_target(closes, -0.05)
    assert all(r["rate"] == 0 for r in down["rates"]) and down["median_days"] is None


def test_pace_estimate_and_its_reading():
    closes = [100.0 * 1.10 ** (i / 252) for i in range(1261)]   # exactly +10% a year for 5 years
    pace = sl.pace_estimate(closes, 0.21)
    assert abs(pace["cagr"] - 0.10) < 1e-9 and abs(pace["months"] - 24) < 1e-6
    assert sl.pace_estimate(closes, -0.10)["months"] is None      # a falling target against a rising pace
    text = sl.reach_reading(0.21, sl.time_to_target(closes, 0.21), pace, len(closes))
    assert "never made a 21% rise within 12 months" in text and "about 24 months" in text


def test_build_analysis_adds_the_forecast_block():
    a = sl.build_analysis(chart(), None, SUMMARY)
    assert a["analyst"]["analysts"] == 30
    assert [r["key"] for r in a["reach"]] == ["high", "mean", "low"]
    assert len(a["forecast_chart"]["dates"]) == len(a["forecast_chart"]["closes"]) <= sl.FORECAST_HISTORY_DAYS
    assert sl.build_analysis(chart(), None, None)["reach"] == []


def test_own_forecast_is_the_5_50_95_percentiles_of_past_12_month_moves():
    closes = [100.0 * 1.10 ** (i / 252) for i in range(3 * 252 + 1)]   # every 12-month move is exactly +10%
    f = sl.own_forecast(closes, price=200.0)
    for key in ("low", "mean", "high"):
        assert abs(f["targets"][key]["pct"] - 0.10) < 1e-9 and abs(f["targets"][key]["price"] - 220.0) < 1e-6
    assert abs(f["years"] - 3) < 1e-9
    assert sl.own_forecast(closes[:400], 100.0) is None                  # under 2 years: no estimate


def test_without_analysts_the_page_uses_our_own_range():
    closes = [100 + 10 * ((i // 60) % 2) + i * 0.05 for i in range(800)]
    a = sl.build_analysis(bars_chart(closes), None, None)
    assert a["forecast_source"] == "own" and a["targets"]["low"]["price"] <= a["targets"]["high"]["price"]
    assert [r["label"] for r in a["reach"]][:1] == ["Top of range"]
    with_analysts = sl.build_analysis(bars_chart(closes), None, SUMMARY)
    assert with_analysts["forecast_source"] == "analysts" and with_analysts["targets"]["mean"]["price"] == 120.0


def test_finnhub_replies_become_the_yahoo_shapes_the_page_reads():
    recs = [{"period": "2026-11-01", "strongBuy": 1, "buy": 1, "hold": 1, "sell": 0, "strongSell": 0},
            {"period": "2026-12-01", "strongBuy": 11, "buy": 40, "hold": 12, "sell": 2, "strongSell": 0}]
    metric = {"metric": {"marketCapitalization": 3207204.7, "peTTM": 13.9, "epsTTM": 9.52, "currentDividendYieldTTM": 0.77}}
    quote, summary = sl.finnhub_to_yahoo(recs, metric, None)
    assert abs(quote["marketCap"] - 3.2072047e12) < 1e3 and quote["trailingPE"] == 13.9 and quote["dividendYield"] == 0.77
    assert summary["recommendationTrend"]["trend"][0]["buy"] == 40 and "financialData" not in summary
    a = sl.build_analysis(chart(), quote, summary)
    assert a["analyst"]["rating"]["total"] == 65 and a["analyst"]["rating"]["verdict"] == "Buy"
    assert abs(a["div_yield"] - 0.0077) < 1e-12 and a["pe"] == 13.9


def test_finnhub_paid_price_target_is_used_when_present_and_empty_replies_give_nothing():
    _, summary = sl.finnhub_to_yahoo([{"period": "2026-12-01", "buy": 5}], None,
                                     {"targetMean": 230.0, "targetHigh": 369.0, "targetLow": 64.6, "targetMedian": 228.0})
    v = sl.analyst_view(summary, 132.82)
    assert v["analysts"] == 5 and v["targets"]["high"]["price"] == 369.0
    assert sl.finnhub_to_yahoo(None, None, None) == (None, None)
    assert sl.finnhub_to_yahoo([], {"metric": {}}, {}) == (None, None)


def test_finnhub_is_only_asked_for_us_stocks_and_only_with_a_key(monkeypatch):
    calls = []
    monkeypatch.setattr(sl, "fetch_quote", lambda s: None)
    monkeypatch.setattr(sl, "fetch_summary", lambda s: None)
    monkeypatch.setattr(sl, "fetch_finnhub", lambda s, k: calls.append(s) or ({"trailingPE": 10.0}, None))
    sl._slow_cache.clear(); sl._sources.clear()
    monkeypatch.delenv("FINNHUB_API_KEY", raising=False)
    monkeypatch.delenv("FINNHUB_STOCK_ANALYSIS_KEY", raising=False)
    assert sl._slow_data("NVDA") == (None, None) and calls == []
    monkeypatch.setenv("FINNHUB_STOCK_ANALYSIS_KEY", "k")
    assert sl._slow_data("D05.SI") == (None, None) and calls == []
    assert sl._slow_data("NVDA") == ({"trailingPE": 10.0}, None) and calls == ["NVDA"] and sl._sources["NVDA"] == "Finnhub"


def test_bot_confidence_uses_the_bots_formula_and_thresholds():
    import math
    flat = [100.0] * 200
    b = sl.bot_confidence(flat, None)
    assert abs(b["confidence"] - 50) < 1e-9 and b["verdict"] == "Hold"
    rising = [100.0] * 60 + [100.0 + i for i in range(140)]          # momentum = closes[-22] / closes[-127] - 1
    b = sl.bot_confidence(rising, None)
    m = rising[-22] / rising[-127] - 1
    assert abs(b["confidence"] - 100 / (1 + math.exp(-0.6 * m / 0.15))) < 1e-9
    assert b["verdict"] == "Strong buy" and b["needle"]["x"] > 100      # needle on the buy (right) side
    falling = [300.0 - i for i in range(200)]
    assert sl.bot_confidence(falling, None)["verdict"] in ("Sell", "Strong sell")
    assert sl.bot_confidence([100.0] * 100, None) is None
    # 60-70% is "Buy", the bot's watch band
    for conf, label in ((75, "Strong buy"), (65, "Buy"), (50, "Hold"), (35, "Sell"), (20, "Strong sell")):
        assert next(lab for cut, lab, _ in sl.CONFIDENCE_LEVELS if conf >= cut) == label

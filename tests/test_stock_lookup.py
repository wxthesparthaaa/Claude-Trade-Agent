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

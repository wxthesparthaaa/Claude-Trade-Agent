"""
Run with:
    pytest tests/test_tiger_stock_bars_adapter.py -v
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from tigeropen.common.consts import BarPeriod, TradingSession

from tiger_stock_bars_adapter import fetch_stock_bars


class RecordingQuoteClient:
    def __init__(self):
        self.calls = []

    def get_bars(self, symbols, **kwargs):
        self.calls.append((symbols, kwargs))
        return "bars"


def test_daily_bars_are_pinned_to_the_regular_session():
    """From 2026-12-06 US stocks trade ~23h/day; the bot's signals, stops and backtests all assume the 9:30-16:00 ET daily bar."""
    qc = RecordingQuoteClient()
    assert fetch_stock_bars(qc, "NVDA", limit=300) == "bars"
    symbols, kwargs = qc.calls[0]
    assert symbols == ["NVDA"]
    assert kwargs == {"period": BarPeriod.DAY, "limit": 300, "trade_session": TradingSession.Regular}

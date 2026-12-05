"""
Run with:
    pytest tests/test_dashboard_metrics.py -v
"""
import os
import sys
from datetime import date
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from dashboard_metrics import (
    weekly_gains, combine_weekly, trade_record, combine_records, unbacked_positions,
)

TODAY = date(2026, 12, 4)   # a Friday


def h(day, capital, kind=None):
    entry = {"date": day, "capital": capital}
    if kind:
        entry["type"] = kind
    return entry


def test_weekly_gain_runs_from_the_previous_weeks_close():
    series = weekly_gains([h("2026-11-20", 1000), h("2026-11-27", 1100), h("2026-12-01", 1050), h("2026-12-04", 1210)], TODAY)
    assert [r["week"] for r in series] == ["2026-11-16", "2026-11-23", "2026-11-30"]
    assert series[1]["pnl"] == 100 and abs(series[1]["pct"] - 0.10) < 1e-6
    assert series[2]["pnl"] == 110 and abs(series[2]["pct"] - 0.10) < 1e-6 and series[2]["base"] == 1100


def test_a_reset_is_not_counted_as_a_gain_or_a_loss():
    series = weekly_gains([h("2026-11-27", 1000), h("2026-12-01", 5000, "reset"), h("2026-12-03", 5100)], TODAY)
    this_week = series[-1]
    assert this_week["pnl"] == 100 and abs(this_week["pct"] - 0.02) < 1e-6 and this_week["base"] == 5000


def test_quiet_weeks_are_flat_and_only_the_last_n_weeks_are_kept():
    history = [h("2026-08-03", 1000), h("2026-08-04", 1200), h("2026-12-02", 1260)]
    series = weekly_gains(history, TODAY, weeks=3)
    assert [r["week"] for r in series] == ["2026-11-16", "2026-11-23", "2026-11-30"]
    assert series[0]["pnl"] == 0 and series[0]["base"] == 1200        # carried capital, from before the window
    assert abs(series[-1]["pct"] - 0.05) < 1e-6
    assert weekly_gains([], TODAY) == []


def test_combined_weeks_weigh_each_portfolio_by_its_capital():
    big = weekly_gains([h("2026-11-27", 9000), h("2026-12-02", 9000)], TODAY, weeks=1)
    small = weekly_gains([h("2026-11-27", 1000), h("2026-12-02", 1100)], TODAY, weeks=1)
    total = combine_weekly([big, small])
    assert total[0]["pnl"] == 100 and total[0]["base"] == 10000 and abs(total[0]["pct"] - 0.01) < 1e-6


def trade(status, pnl):
    return SimpleNamespace(status=status, realized_pnl=pnl, symbol="X")


def test_win_rate_counts_only_closed_trades_with_a_result():
    record = trade_record([trade("CLOSED", 10), trade("CLOSED", -5), trade("CLOSED", 3), trade("OPEN", 99), trade("CLOSED", None)])
    assert (record["wins"], record["losses"], record["closed"], record["realized"]) == (2, 1, 3, 8)
    assert abs(record["rate"] - 2 / 3) < 1e-9
    assert trade_record([])["rate"] is None
    both = combine_records([record, trade_record([trade("CLOSED", -1)])])
    assert (both["wins"], both["closed"], both["realized"]) == (2, 4, 7)


def test_open_journal_entries_the_broker_does_not_hold_are_reported():
    entries = [SimpleNamespace(symbol="XOM", status="OPEN"), SimpleNamespace(symbol="KO", status="OPEN"),
               SimpleNamespace(symbol="MO", status="CLOSED")]
    for e, opened in zip(entries, ("2026-11-23T14:35", "2026-09-18T13:35", "2026-08-17T13:32")):
        e.opened_at = opened
    held = [{"symbol": "KO", "quantity": 41}]
    assert unbacked_positions(entries, held) == ["XOM"]
    assert unbacked_positions(entries, held, since="2026-08-15") == ["XOM"]
    assert unbacked_positions(entries, held, since="2026-12-01") == []     # a later reset re-anchored cash

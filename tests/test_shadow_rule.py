"""
Run with:
    pytest tests/test_shadow_rule.py -v
"""
import json
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import shadow_rule as sr
from execution import OrderInstruction

TODAY = date(2026, 12, 28)       # a Monday


def weekdays(end, n):
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d -= timedelta(days=1)
    return out[::-1]


def history(daily_growth, start=100.0, volume=1_000_000, end=TODAY, n=200):
    days = weekdays(end, n)
    return {"bars": [(d, start * (1 + daily_growth) ** i, volume) for i, d in enumerate(days)], "dividends": []}


def test_members_are_read_from_the_constituents_table_in_yahoo_form():
    html = ('<table class="wikitable sortable"><tr><th>Symbol</th><th>Security</th></tr>'
            '<tr><td>AAPL</td><td>Apple</td></tr><tr><td>BRK.B</td><td>Berkshire</td></tr></table>'
            '<table class="wikitable"><tr><th>x</th></tr><tr><td>NOPE</td></tr></table>')
    assert sr.parse_members(html) == ["AAPL", "BRK-B"]
    assert sr.parse_members("<p>nothing</p>") == []


def test_pool_ranks_by_dollar_volume_before_today_and_needs_enough_history():
    big, small = history(0.0, volume=5_000_000), history(0.0, volume=1_000_000)
    spike = history(0.0, volume=10)
    spike["bars"][-1] = (TODAY.isoformat(), 100.0, 10 ** 12)          # today's volume is not yet known at the open
    new_listing = history(0.0, volume=10 ** 9, n=50)
    got = sr.rank_pool({"SMALL": small, "BIG": big, "SPIKE": spike, "NEW": new_listing}, TODAY, size=2)
    assert got == ["BIG", "SMALL"]
    assert sr.quarter_of(date(2026, 12, 28)) == "2026Q4" and sr.quarter_of(date(2027, 1, 2)) == "2027Q1"


def test_fills_sell_first_never_overspend_and_charge_commission():
    positions = {"OLD": {"quantity": 10, "average_cost": 50.0}}
    buy = OrderInstruction("NEW", "BUY", 100, 100 * 20.0, "in")
    sell = OrderInstruction("OLD", "SELL", 10, 10 * 60.0, "out")
    after, delta, trades = sr.apply_fills(positions, 100.0, [buy, sell], "2026-12-28")
    # sell: +600 - 2.98; then cash 697.02 buys int((697.02 - 2.98) / 20) = 34 shares
    assert "OLD" not in after and after["NEW"]["quantity"] == 34 and after["NEW"]["average_cost"] == 20.0
    assert abs(delta - (600 - 2.98 - 34 * 20 - 2.98)) < 1e-9
    assert [t["action"] for t in trades] == ["SELL", "BUY"]
    assert positions["OLD"]["quantity"] == 10                          # input untouched


def test_the_shadow_cannot_place_orders():
    assert not hasattr(sr.ShadowTradeClient({}), "place_order")
    source = open(sr.__file__, encoding="utf-8").read()
    assert "import order_execution" not in source and "from order_execution" not in source
    assert "tiger_order_adapter" not in source


def run(tmp_path, today, histories, members=None, live_cash=1000.0, live_positions=None, **kw):
    def history_fn(symbol):
        return histories[symbol]
    return sr.run_shadow(
        state_path=str(tmp_path / "shadow_rule.json"), ledger_path=str(tmp_path / "shadow_ledger.json"),
        live_cash=live_cash, live_positions=live_positions or {}, today=today,
        members_fn=lambda: members or [], history_fn=history_fn, pause=0, **kw)


def seeded(tmp_path, pool):
    with open(tmp_path / "shadow_rule.json", "w") as f:
        json.dump({"pool": pool, "pool_quarter": "2026Q4"}, f)


def test_a_day_is_recorded_once_and_only_when_the_market_traded(tmp_path):
    histories = {"SPY": history(0.001), "UP": history(0.004), "FLAT": history(0.0), "LIVE": history(0.0, start=50)}
    seeded(tmp_path, ["UP", "FLAT"])
    saturday = run(tmp_path, date(2026, 12, 26), histories)
    assert saturday == {"ran": False, "why": "US market did not trade today"}

    first = run(tmp_path, TODAY, histories, live_cash=900.0, live_positions={"LIVE": 2})
    assert first["ran"] and first["live"] == 1000.0
    # it starts with the live book's money and buys the steady riser at the live bot's own rules; the flat name fails the gate
    assert [t["symbol"] for t in first["trades"]] == ["UP"]
    state = sr.load_state(str(tmp_path / "shadow_rule.json"))
    assert state["start_capital"] == 1000.0 and list(state["positions"]) == ["UP"]
    assert abs(first["shadow"] - (1000.0 - sr.COMMISSION)) < 1e-6
    assert run(tmp_path, TODAY, histories)["why"] == "already recorded today"

    tomorrow = TODAY + timedelta(days=1)
    later = {s: history(g, start=p, end=tomorrow, n=201) for s, g, p in
             (("SPY", 0.001, 100), ("UP", 0.004, 100), ("FLAT", 0.0, 100), ("LIVE", 0.0, 50))}
    second = run(tmp_path, tomorrow, later, live_cash=900.0, live_positions={"LIVE": 2})
    assert second["ran"] and second["trades"] == [] and second["shadow"] > first["shadow"]
    s = sr.summary(sr.load_state(str(tmp_path / "shadow_rule.json")))
    assert s["days"] == 2 and s["shadow_pct"][-1] > s["shadow_pct"][0] and s["live_pct"][-1] == 0 and "UP" in s["shadow_holdings"]


def test_a_failed_list_refresh_keeps_the_old_list_and_a_first_failure_skips(tmp_path):
    histories = {"SPY": history(0.001), "UP": history(0.004)}

    def boom():
        raise RuntimeError("wikipedia down")

    out = sr.run_shadow(state_path=str(tmp_path / "s.json"), ledger_path=str(tmp_path / "l.json"), live_cash=1000.0,
                        live_positions={}, today=TODAY, members_fn=boom, history_fn=lambda s: histories[s], pause=0)
    assert not out["ran"] and "could not build the rule list" in out["why"]
    with open(tmp_path / "s.json", "w") as f:
        json.dump({"pool": ["UP"], "pool_quarter": "2026Q3"}, f)
    out = sr.run_shadow(state_path=str(tmp_path / "s.json"), ledger_path=str(tmp_path / "l.json"), live_cash=1000.0,
                        live_positions={}, today=TODAY, members_fn=boom, history_fn=lambda s: histories[s], pause=0)
    assert out["ran"] and any("kept last quarter" in n for n in out["notes"])


def test_a_live_capital_reset_is_not_counted_as_a_live_gain(tmp_path):
    state = {"start_date": "2026-12-28", "start_capital": 1000.0, "positions": {}, "history": [
        {"date": "2026-12-28", "shadow": 1000.0, "live": 1000.0},
        {"date": "2026-12-29", "shadow": 1010.0, "live": 1100.0},
        {"date": "2026-12-30", "shadow": 1010.0, "live": 5000.0, "live_reset": True},
        {"date": "2026-12-31", "shadow": 1020.0, "live": 5500.0}]}
    s = sr.summary(state)
    assert [round(x, 4) for x in s["live_pct"]] == [0.0, 0.1, 0.1, 0.21]
    assert sr.summary({}) == {"started": False, "pool": []}

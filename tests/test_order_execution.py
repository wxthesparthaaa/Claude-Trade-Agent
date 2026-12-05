"""
Run with:
    pytest tests/test_order_execution.py -v

Uses fake TradeClient/UniverseEntry stand-ins -- no real network calls,
no real orders ever placed by these tests.
"""
import sys
import os
from dataclasses import dataclass

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest
from tigeropen.common.consts import OrderStatus
import order_execution
from order_execution import execute_instructions
from execution import OrderInstruction


@dataclass
class FakeUniverseEntry:
    symbol: str
    currency: str
    exchange: str = ""


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch):
    monkeypatch.setattr(order_execution.time, "sleep", lambda seconds: None)


@dataclass
class FakeOrder:
    """Shaped like the real SDK order: status is the OrderStatus ENUM and `filled` is a share count."""
    id: int
    status: OrderStatus
    filled_cash_amount: float
    commission: float
    filled: int = 1
    reason: str = ""


@dataclass
class FakeContract:
    symbol: str
    market_value: float = 0.0


@dataclass
class FakePosition:
    contract: FakeContract
    market_value: float


class FakeTradeClient:
    def __init__(self, orders, positions_after, raise_on_call_index=None):
        self._orders = orders
        self._positions_after = positions_after
        self.placed_orders = []
        self._next_id = 1
        self._raise_on_call_index = raise_on_call_index
        self._call_count = 0

    def get_positions(self):
        return self._positions_after

    def get_orders(self):
        return self._orders

    def place_order(self, order):
        call_index = self._call_count
        self._call_count += 1
        if call_index == self._raise_on_call_index:
            raise RuntimeError("Tiger rejected this order")
        order.id = self._next_id
        self._next_id += 1
        self.placed_orders.append(order)


def _stub_no_telegram(monkeypatch):
    def raise_not_found():
        raise FileNotFoundError("not configured")
    monkeypatch.setattr(order_execution, "get_telegram_config", raise_not_found)


def _stub_no_github(monkeypatch):
    monkeypatch.setattr(order_execution, "push_state_to_github", lambda p: False)


def test_execute_instructions_buy_updates_ledger_and_reports(tmp_path, monkeypatch):
    _stub_no_telegram(monkeypatch)
    _stub_no_github(monkeypatch)
    ledger_path = str(tmp_path / "ledger.json")

    from strategy_ledger import load_or_init_ledger
    load_or_init_ledger(ledger_path, 1000.0)

    fake_orders = [FakeOrder(id=1, status=OrderStatus.FILLED, filled_cash_amount=196.57, commission=2.98)]
    fake_positions_after = [FakePosition(FakeContract("NVDA"), market_value=196.48)]
    trade_client = FakeTradeClient(fake_orders, fake_positions_after)

    universe_by_symbol = {"NVDA": FakeUniverseEntry("NVDA", "USD")}
    instructions = [OrderInstruction("NVDA", "BUY", 1, 196.57, "top satellite pick")]

    class FakeClientConfig:
        account = "12345"

    result = execute_instructions(
        trade_client, FakeClientConfig(), universe_by_symbol, instructions,
        sleeve_by_symbol={"NVDA": "satellite"}, capital=1000.0, ledger_path=ledger_path,
    )

    assert len(trade_client.placed_orders) == 1
    assert result.order_ids == [1]
    assert result.cash_delta == -(196.57 + 2.98)
    assert result.total_invested_after == 196.48
    assert result.new_capital == pytest.approx(1000.0 - 199.55 + 196.48)
    assert "BUY 1 NVDA" in result.telegram_text
    assert result.telegram_sent is False  # Telegram unconfigured in this test


def test_execute_instructions_sell_nets_commission_from_proceeds(tmp_path, monkeypatch):
    # Regression test for a real bug this test caught: commission was being
    # ADDED to sell proceeds instead of subtracted, overstating cash_reserve
    # by 2x the commission on every future sell (never exercised before
    # since every real trade so far had been a BUY).
    _stub_no_telegram(monkeypatch)
    _stub_no_github(monkeypatch)
    ledger_path = str(tmp_path / "ledger.json")

    from strategy_ledger import load_or_init_ledger, apply_trade_and_snapshot
    load_or_init_ledger(ledger_path, 1000.0)
    apply_trade_and_snapshot(ledger_path, cash_delta=-500.0, positions_value_now=500.0, as_of="2026-08-01")

    fake_orders = [FakeOrder(id=1, status=OrderStatus.FILLED, filled_cash_amount=510.0, commission=3.0)]
    trade_client = FakeTradeClient(fake_orders, positions_after=[])

    universe_by_symbol = {"NVDA": FakeUniverseEntry("NVDA", "USD")}
    instructions = [OrderInstruction("NVDA", "SELL", 1, 510.0, "exit")]

    class FakeClientConfig:
        account = "12345"

    result = execute_instructions(
        trade_client, FakeClientConfig(), universe_by_symbol, instructions,
        sleeve_by_symbol={"NVDA": "satellite"}, capital=1000.0, ledger_path=ledger_path,
    )

    assert result.cash_delta == 510.0 - 3.0
    assert result.total_invested_after == 0.0
    assert result.new_capital == pytest.approx(500.0 + 507.0)


def test_execute_instructions_falls_back_to_sizing_estimate_when_fill_data_missing(tmp_path, monkeypatch):
    _stub_no_telegram(monkeypatch)
    _stub_no_github(monkeypatch)
    ledger_path = str(tmp_path / "ledger.json")

    from strategy_ledger import load_or_init_ledger
    load_or_init_ledger(ledger_path, 1000.0)

    # No matching order in get_orders() -- fill data not ready yet.
    trade_client = FakeTradeClient(orders=[], positions_after=[FakePosition(FakeContract("NVDA"), market_value=200.0)])

    universe_by_symbol = {"NVDA": FakeUniverseEntry("NVDA", "USD")}
    instructions = [OrderInstruction("NVDA", "BUY", 1, 196.57, "top satellite pick")]

    class FakeClientConfig:
        account = "12345"

    result = execute_instructions(
        trade_client, FakeClientConfig(), universe_by_symbol, instructions,
        sleeve_by_symbol={"NVDA": "satellite"}, capital=1000.0, ledger_path=ledger_path,
    )

    assert result.cash_delta == -196.57  # fell back to the sizing-time notional


def test_execute_instructions_reports_state_pushed_false_and_warns(tmp_path, monkeypatch, capsys):
    _stub_no_telegram(monkeypatch)
    _stub_no_github(monkeypatch)  # push_state_to_github stubbed to return False
    ledger_path = str(tmp_path / "ledger.json")

    from strategy_ledger import load_or_init_ledger
    load_or_init_ledger(ledger_path, 1000.0)

    fake_orders = [FakeOrder(id=1, status=OrderStatus.FILLED, filled_cash_amount=196.57, commission=2.98)]
    trade_client = FakeTradeClient(fake_orders, positions_after=[FakePosition(FakeContract("NVDA"), market_value=196.48)])

    class FakeClientConfig:
        account = "12345"

    result = execute_instructions(
        trade_client, FakeClientConfig(), {"NVDA": FakeUniverseEntry("NVDA", "USD")},
        [OrderInstruction("NVDA", "BUY", 1, 196.57, "top pick")],
        sleeve_by_symbol={"NVDA": "satellite"}, capital=1000.0, ledger_path=ledger_path,
    )

    assert result.state_pushed is False
    assert "WARNING" in capsys.readouterr().out


def test_execute_instructions_reports_state_pushed_true(tmp_path, monkeypatch):
    _stub_no_telegram(monkeypatch)
    monkeypatch.setattr(order_execution, "push_state_to_github", lambda p: True)
    ledger_path = str(tmp_path / "ledger.json")

    from strategy_ledger import load_or_init_ledger
    load_or_init_ledger(ledger_path, 1000.0)

    fake_orders = [FakeOrder(id=1, status=OrderStatus.FILLED, filled_cash_amount=196.57, commission=2.98)]
    trade_client = FakeTradeClient(fake_orders, positions_after=[FakePosition(FakeContract("NVDA"), market_value=196.48)])

    class FakeClientConfig:
        account = "12345"

    result = execute_instructions(
        trade_client, FakeClientConfig(), {"NVDA": FakeUniverseEntry("NVDA", "USD")},
        [OrderInstruction("NVDA", "BUY", 1, 196.57, "top pick")],
        sleeve_by_symbol={"NVDA": "satellite"}, capital=1000.0, ledger_path=ledger_path,
    )

    assert result.state_pushed is True


def test_execute_instructions_sends_telegram_when_configured(tmp_path, monkeypatch):
    _stub_no_github(monkeypatch)
    sent = []

    class FakeTelegramConfig:
        bot_token = "tok"
        chat_id = "chat"

    monkeypatch.setattr(order_execution, "get_telegram_config", lambda: FakeTelegramConfig())
    monkeypatch.setattr(order_execution, "send_message", lambda text, token, chat_id: sent.append(text))

    ledger_path = str(tmp_path / "ledger.json")
    from strategy_ledger import load_or_init_ledger
    load_or_init_ledger(ledger_path, 1000.0)

    fake_orders = [FakeOrder(id=1, status=OrderStatus.FILLED, filled_cash_amount=196.57, commission=2.98)]
    trade_client = FakeTradeClient(fake_orders, positions_after=[FakePosition(FakeContract("NVDA"), market_value=196.48)])

    class FakeClientConfig:
        account = "12345"

    result = execute_instructions(
        trade_client, FakeClientConfig(), {"NVDA": FakeUniverseEntry("NVDA", "USD")},
        [OrderInstruction("NVDA", "BUY", 1, 196.57, "top pick")],
        sleeve_by_symbol={"NVDA": "satellite"}, capital=1000.0, ledger_path=ledger_path,
    )

    assert result.telegram_sent is True
    assert len(sent) == 1


def test_execute_instructions_without_journal_path_writes_no_journal(tmp_path, monkeypatch):
    _stub_no_telegram(monkeypatch)
    _stub_no_github(monkeypatch)
    ledger_path = str(tmp_path / "ledger.json")
    from strategy_ledger import load_or_init_ledger
    load_or_init_ledger(ledger_path, 1000.0)

    fake_orders = [FakeOrder(id=1, status=OrderStatus.FILLED, filled_cash_amount=196.57, commission=2.98)]
    trade_client = FakeTradeClient(fake_orders, positions_after=[FakePosition(FakeContract("NVDA"), market_value=196.48)])

    class FakeClientConfig:
        account = "12345"

    execute_instructions(
        trade_client, FakeClientConfig(), {"NVDA": FakeUniverseEntry("NVDA", "USD")},
        [OrderInstruction("NVDA", "BUY", 1, 196.57, "top pick")],
        sleeve_by_symbol={"NVDA": "satellite"}, capital=1000.0, ledger_path=ledger_path,
    )  # journal_path omitted entirely -- must not error, must not create a journal file anywhere

    assert not os.path.exists(str(tmp_path / "journal.json"))


def test_execute_instructions_with_journal_path_records_the_fill(tmp_path, monkeypatch):
    _stub_no_telegram(monkeypatch)
    _stub_no_github(monkeypatch)
    monkeypatch.setattr(order_execution, "push_binary_file", lambda data, path: True)
    ledger_path = str(tmp_path / "ledger.json")
    journal_path = str(tmp_path / "journal.json")
    from strategy_ledger import load_or_init_ledger
    load_or_init_ledger(ledger_path, 1000.0)

    fake_orders = [FakeOrder(id=1, status=OrderStatus.FILLED, filled_cash_amount=200.0, commission=0.0, filled=2)]
    trade_client = FakeTradeClient(fake_orders, positions_after=[FakePosition(FakeContract("NVDA"), market_value=200.0)])

    class FakeClientConfig:
        account = "12345"

    execute_instructions(
        trade_client, FakeClientConfig(), {"NVDA": FakeUniverseEntry("NVDA", "USD")},
        [OrderInstruction("NVDA", "BUY", 2, 200.0, "top satellite pick")],
        sleeve_by_symbol={"NVDA": "satellite"}, capital=1000.0, ledger_path=ledger_path,
        journal_path=journal_path, confidence_by_symbol={"NVDA": 81.4},
    )

    from trade_journal import load_journal
    entries = load_journal(journal_path)
    assert len(entries) == 1
    assert entries[0].symbol == "NVDA"
    assert entries[0].quantity == 2
    assert entries[0].entry_price == pytest.approx(100.0)  # 200.0 filled_cash_amount / 2 shares
    assert entries[0].confidence_pct == 81.4
    assert entries[0].sleeve == "satellite"
    assert entries[0].status == "OPEN"


def test_execute_instructions_journal_failure_does_not_break_execution(tmp_path, monkeypatch, capsys):
    """The trade itself must still succeed even if the journal write
    fails for some reason (e.g. an unregistered STATE_FILES path)."""
    _stub_no_telegram(monkeypatch)
    _stub_no_github(monkeypatch)
    ledger_path = str(tmp_path / "ledger.json")
    from strategy_ledger import load_or_init_ledger
    load_or_init_ledger(ledger_path, 1000.0)

    fake_orders = [FakeOrder(id=1, status=OrderStatus.FILLED, filled_cash_amount=196.57, commission=2.98)]
    trade_client = FakeTradeClient(fake_orders, positions_after=[FakePosition(FakeContract("NVDA"), market_value=196.48)])

    class FakeClientConfig:
        account = "12345"

    def raise_error(*a, **k):
        raise RuntimeError("simulated journal failure")
    monkeypatch.setattr(order_execution, "record_fills", raise_error)

    result = execute_instructions(
        trade_client, FakeClientConfig(), {"NVDA": FakeUniverseEntry("NVDA", "USD")},
        [OrderInstruction("NVDA", "BUY", 1, 196.57, "top pick")],
        sleeve_by_symbol={"NVDA": "satellite"}, capital=1000.0, ledger_path=ledger_path,
        journal_path=str(tmp_path / "journal.json"),
    )

    assert result.new_capital is not None  # the trade itself still completed
    assert "WARNING" in capsys.readouterr().out


def test_execute_instructions_one_rejected_order_does_not_lose_the_others(tmp_path, monkeypatch, capsys):
    """Regression test: a real Tiger rejection for one instruction (e.g.
    a market order placed outside that symbol's own regular trading
    hours) used to propagate straight out of the loop, aborting the
    whole batch -- including the ledger/journal update for orders
    ALREADY placed successfully before it. Confirmed live: one HK-hours
    scan with a US candidate in it aborted entirely with "Market order
    is only available during regular trading hours (09:30-16:00 ET)",
    losing the pending-approval record for every candidate in that run,
    not just the US one. The loop must now be resilient per-instruction."""
    _stub_no_telegram(monkeypatch)
    _stub_no_github(monkeypatch)
    ledger_path = str(tmp_path / "ledger.json")

    from strategy_ledger import load_or_init_ledger
    load_or_init_ledger(ledger_path, 1000.0)

    fake_orders = [FakeOrder(id=1, status=OrderStatus.FILLED, filled_cash_amount=196.57, commission=2.98)]
    fake_positions_after = [FakePosition(FakeContract("NVDA"), market_value=196.48)]
    # First place_order call (NVDA) succeeds; second call (AAPL) raises.
    trade_client = FakeTradeClient(fake_orders, fake_positions_after, raise_on_call_index=1)

    universe_by_symbol = {
        "NVDA": FakeUniverseEntry("NVDA", "USD"),
        "AAPL": FakeUniverseEntry("AAPL", "USD"),
    }
    instructions = [
        OrderInstruction("NVDA", "BUY", 1, 196.57, "top satellite pick"),
        OrderInstruction("AAPL", "BUY", 1, 220.0, "gets rejected"),
    ]

    class FakeClientConfig:
        account = "12345"

    result = execute_instructions(
        trade_client, FakeClientConfig(), universe_by_symbol, instructions,
        sleeve_by_symbol={"NVDA": "satellite", "AAPL": "satellite"}, capital=1000.0, ledger_path=ledger_path,
    )

    assert len(trade_client.placed_orders) == 1  # only NVDA actually went through
    assert result.order_ids == [1]
    assert result.placed == [instructions[0]]
    assert result.cash_delta == -(196.57 + 2.98)  # NVDA's ledger effect is NOT lost
    assert "Order placement failed for AAPL" in capsys.readouterr().out


def _run(tmp_path, monkeypatch, orders, instructions, held_after=()):
    """Executes against a $1,000 ledger; returns (result, journal entries)."""
    _stub_no_telegram(monkeypatch)
    _stub_no_github(monkeypatch)
    monkeypatch.setattr(order_execution, "push_binary_file", lambda data, path: True)
    from strategy_ledger import load_or_init_ledger
    from trade_journal import load_journal
    ledger_path, journal_path = str(tmp_path / "ledger.json"), str(tmp_path / "journal.json")
    load_or_init_ledger(ledger_path, 1000.0)
    client = FakeTradeClient(orders, positions_after=[FakePosition(FakeContract(s), v) for s, v in held_after])
    config = type("Config", (), {"account": "12345"})()
    universe = {i.symbol: FakeUniverseEntry(i.symbol, "USD") for i in instructions}
    result = execute_instructions(client, config, universe, instructions,
                                  sleeve_by_symbol={i.symbol: "core" for i in instructions}, capital=1000.0,
                                  ledger_path=ledger_path, journal_path=journal_path, portfolio_label="Dividend Portfolio")
    return result, load_journal(journal_path)


@pytest.mark.parametrize("status", [OrderStatus.EXPIRED, OrderStatus.REJECTED, OrderStatus.CANCELLED])
def test_an_order_that_never_fills_books_nothing(tmp_path, monkeypatch, status):
    """The XOM bug: two buys expired unfilled ("This stock can only be closed") yet were booked as owned."""
    orders = [FakeOrder(id=1, status=status, filled_cash_amount=0.0, commission=0.0, filled=0,
                        reason="This stock can only be closed")]
    result, journal = _run(tmp_path, monkeypatch, orders, [OrderInstruction("XOM", "BUY", 29, 4563.0, "top pick")])
    assert result.cash_delta == 0.0 and result.new_capital == 1000.0
    assert journal == []
    assert "did NOT fill" in result.telegram_text and "This stock can only be closed" in result.telegram_text
    assert "Orders placed:" not in result.telegram_text


def test_a_partial_fill_books_only_the_filled_shares(tmp_path, monkeypatch):
    orders = [FakeOrder(id=1, status=OrderStatus.CANCELLED, filled_cash_amount=300.0, commission=2.98, filled=3)]
    result, journal = _run(tmp_path, monkeypatch, orders, [OrderInstruction("KO", "BUY", 5, 510.0, "add")], [("KO", 300.0)])
    assert result.cash_delta == -(300.0 + 2.98)
    assert journal[0].quantity == 3 and journal[0].entry_price == pytest.approx(100.0)
    assert "only 3 of 5 filled" in result.telegram_text and "BUY 3 KO" in result.telegram_text


def test_a_real_fill_uses_the_brokers_price_and_commission_not_the_estimate(tmp_path, monkeypatch):
    orders = [FakeOrder(id=1, status=OrderStatus.FILLED, filled_cash_amount=205.0, commission=2.98, filled=2)]
    result, journal = _run(tmp_path, monkeypatch, orders, [OrderInstruction("KO", "BUY", 2, 200.0, "add")], [("KO", 205.0)])
    assert result.cash_delta == -(205.0 + 2.98) and result.not_filled == []
    assert journal[0].entry_price == pytest.approx(102.5)


def test_one_dead_order_does_not_stop_the_filled_one_being_booked(tmp_path, monkeypatch):
    orders = [FakeOrder(id=1, status=OrderStatus.FILLED, filled_cash_amount=100.0, commission=1.0, filled=1),
              FakeOrder(id=2, status=OrderStatus.EXPIRED, filled_cash_amount=0.0, commission=0.0, filled=0)]
    instructions = [OrderInstruction("KO", "BUY", 1, 100.0, "a"), OrderInstruction("XOM", "BUY", 4, 600.0, "b")]
    result, journal = _run(tmp_path, monkeypatch, orders, instructions, [("KO", 100.0)])
    assert result.cash_delta == -101.0
    assert [e.symbol for e in journal] == ["KO"]


def test_waiting_stops_as_soon_as_every_order_is_final(monkeypatch):
    seen = []
    states = [OrderStatus.PENDING_NEW, OrderStatus.HELD, OrderStatus.FILLED, OrderStatus.FILLED]

    class Client:
        def get_orders(self):
            seen.append(1)
            return [FakeOrder(id=1, status=states[len(seen) - 1], filled_cash_amount=1.0, commission=0.0)]

    order_execution._wait_for_orders(Client(), [1])
    assert len(seen) == 3


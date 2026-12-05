"""
Places one or more already risk-approved order instructions against
Tiger, updates the ledger with real fill data, and sends a Telegram
confirmation. This is the only code (besides tiger_order_adapter.py
itself) that ever calls place_market_order in response to an approved
instruction -- used identically by execute_trades.py's --live batch and
the dashboard's single-instruction /approve/<id> route (a list of one),
so there is exactly one place this sensitive logic lives, not two
independently-maintained copies of it.

Callers MUST have already validated every instruction through
risk_engine.validate_trade() -- this function does not re-check risk,
it only executes what's handed to it.
"""
import dataclasses
import io
import os
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional

from tiger_order_adapter import build_contract, place_market_order
from strategy_ledger import apply_trade_and_snapshot, latest_capital
from telegram_notifier import get_telegram_config, send_message, format_order_placed_update
from state_paths import LEDGER_PATH
from github_state_sync import push_state_to_github, get_github_config, push_binary_file
from trade_journal import record_fills
from journal_export import build_journal_workbook


# Tiger's OrderStatus names for an order that is over and will never fill (any further).
_DEAD_STATUSES = {"CANCELLED", "EXPIRED", "REJECTED"}
_FILL_CHECKS = 5          # how many times to look before giving up on a final status
_FILL_CHECK_SECONDS = 2


def _status_name(order) -> str:
    """Tiger's SDK returns an OrderStatus ENUM, which never equals a plain string: comparing `status == "FILLED"`
    silently failed for every real order until 2026-12-05. Compare names."""
    status = order.status
    return str(getattr(status, "name", status)).upper()


def _wait_for_orders(trade_client, order_ids) -> Dict:
    """Polls until every order we placed is FILLED or dead, or the attempts run out. Returns {id: order}."""
    orders_by_id = {}
    for _ in range(_FILL_CHECKS):
        time.sleep(_FILL_CHECK_SECONDS)
        orders_by_id = {o.id: o for o in (trade_client.get_orders() or [])}
        if all(i in orders_by_id and _status_name(orders_by_id[i]) in _DEAD_STATUSES | {"FILLED"} for i in order_ids):
            break
    return orders_by_id


@dataclass
class ExecutionResult:
    placed: List
    order_ids: List
    cash_delta: float
    total_invested_after: float
    new_capital: float
    telegram_text: str
    telegram_sent: bool
    state_pushed: bool
    not_filled: List[str] = field(default_factory=list)   # anything that did not fill as ordered


def execute_instructions(
    trade_client,
    client_config,
    universe_by_symbol: Dict,
    instructions: List,
    sleeve_by_symbol: Dict[str, str],
    capital: float,
    ledger_path: str = LEDGER_PATH,
    journal_path: Optional[str] = None,
    confidence_by_symbol: Optional[Dict[str, float]] = None,
    portfolio_label: str = "",
) -> ExecutionResult:
    placed = []
    order_ids = []
    for instr in instructions:
        entry = universe_by_symbol[instr.symbol]
        contract = build_contract(instr.symbol, currency=entry.currency, exchange=entry.exchange)
        try:
            order = place_market_order(
                trade_client, account=client_config.account, contract=contract,
                action=instr.action, quantity=instr.quantity,
            )
        except Exception as e:
            # One instruction's rejection (e.g. Tiger refusing a market
            # order outside its own regular hours) must NOT abort the
            # whole batch -- everything already placed in `placed` still
            # needs its ledger/journal update below, or it'd be a real
            # order at the broker that this app never records locally.
            print(
                f"*** Order placement failed for {instr.symbol} {instr.action} {instr.quantity} -- "
                f"skipping it, keeping the {len(placed)} order(s) already placed before it in this "
                f"batch: {type(e).__name__}: {e} ***"
            )
            continue
        placed.append(instr)
        order_ids.append(order.id)

    orders_by_id = _wait_for_orders(trade_client, order_ids)

    # Book only what the broker says happened. booked holds one entry per
    # instruction that (at least partly) filled, carrying the REAL quantity
    # and value; problems holds a plain-English line for anything else.
    cash_delta = 0.0
    booked = []        # (instruction as filled, price per share)
    problems = []
    for instr, order_id in zip(placed, order_ids):
        order = orders_by_id.get(order_id)
        status = _status_name(order) if order is not None else None
        filled_qty = int(getattr(order, "filled", 0) or 0) if order is not None else 0
        if filled_qty > 0:
            value = (order.filled_cash_amount or 0.0) or filled_qty * (getattr(order, "avg_fill_price", 0.0) or 0.0)
            if value <= 0:
                value = instr.notional * filled_qty / instr.quantity
            commission = order.commission or 0.0
            if filled_qty < instr.quantity:
                problems.append(f"{instr.action} {instr.symbol}: only {filled_qty} of {instr.quantity} filled")
        elif status in _DEAD_STATUSES:
            why = getattr(order, "reason", None)
            problems.append(f"{instr.action} {instr.quantity} {instr.symbol} did NOT fill "
                            f"({status.lower()}{': ' + why if why else ''}); nothing recorded")
            continue
        else:
            # Still working, or not reported yet: a market order in regular
            # hours will fill, so record the sizing-time estimate (commission
            # unknown) and say so.
            filled_qty, value, commission = instr.quantity, instr.notional, 0.0
            problems.append(f"{instr.action} {instr.quantity} {instr.symbol}: fill not confirmed yet, recorded at the estimate")
        # BUY: cash out is cost plus fee. SELL: cash in is proceeds MINUS fee.
        cash_delta += -(value + commission) if instr.action == "BUY" else value - commission
        booked.append((dataclasses.replace(instr, quantity=filled_qty, notional=value), value / filled_qty))
    for line in problems:
        print(f"*** {line} ***")

    raw_positions_after = trade_client.get_positions() or []
    total_invested_after = sum(
        p.market_value for p in raw_positions_after
        if p.contract.symbol in sleeve_by_symbol and p.market_value
    )

    ledger = apply_trade_and_snapshot(ledger_path, cash_delta=cash_delta, positions_value_now=total_invested_after)
    state_pushed = push_state_to_github(ledger_path)
    if not state_pushed:
        print(
            "\n*** WARNING: the updated ledger was NOT pushed to GitHub after this trade "
            f"(cash_reserve is only correct in the local copy at {ledger_path} right now). "
            "GITHUB_TOKEN/GITHUB_REPO may not be set in this environment -- if so, the next "
            "process that reads state from GitHub (Render, or another local run) won't see "
            "this trade's effect on cash_reserve until it's pushed manually. This exact "
            "failure mode has caused a real ledger drift before. ***\n"
        )

    if journal_path is not None and booked:
        confidence_lookup = confidence_by_symbol or {}
        fills = [
            {
                "symbol": instr.symbol,
                "sleeve": sleeve_by_symbol.get(instr.symbol, "unknown"),
                "action": instr.action,
                "quantity": instr.quantity,
                "fill_price": fill_price,
                "confidence_pct": confidence_lookup.get(instr.symbol),
                "reason": instr.reason,
            }
            for instr, fill_price in booked
        ]
        opened_at = datetime.now(timezone.utc).isoformat()
        try:
            entries = record_fills(journal_path, fills, opened_at=opened_at)
            push_state_to_github(journal_path)
            xlsx_repo_path = os.path.basename(journal_path).replace(".json", ".xlsx")
            workbook = build_journal_workbook([asdict(e) for e in entries])
            buffer = io.BytesIO()
            workbook.save(buffer)
            push_binary_file(buffer.getvalue(), xlsx_repo_path)
        except Exception as e:
            print(f"WARNING: failed to update trade journal at {journal_path}: {type(e).__name__}: {e}")

    if booked or not problems:
        telegram_text = format_order_placed_update([instr for instr, _ in booked], capital, total_invested_after, portfolio_label)
    else:
        telegram_text = f"[{portfolio_label}] Orders did not fill:" if portfolio_label else "Orders did not fill:"
    if problems:
        telegram_text += "\n" + "\n".join(f"  ! {line}" for line in problems)
    telegram_sent = False
    try:
        telegram_config = get_telegram_config()
        send_message(telegram_text, telegram_config.bot_token, telegram_config.chat_id)
        telegram_sent = True
    except FileNotFoundError:
        pass

    return ExecutionResult(
        placed=placed,
        order_ids=order_ids,
        cash_delta=cash_delta,
        total_invested_after=total_invested_after,
        new_capital=latest_capital(ledger),
        telegram_text=telegram_text,
        telegram_sent=telegram_sent,
        state_pushed=state_pushed,
        not_filled=problems,
    )

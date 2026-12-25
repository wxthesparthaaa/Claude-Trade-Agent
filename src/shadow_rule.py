"""
SHADOW record (no real trades): what the growth bot would have done with a RULE-BUILT stock list instead of its
hand-picked one. The user's decision, 2026-12-26, after research/exp_1225*.py (the rule list failed the ship bar
against a hindsight-inflated baseline; only live, forward evidence can settle it).

Rule: each calendar quarter, the 30 most-traded (average dollar volume over the last 126 sessions) current S&P 500
members, dividend-portfolio names excluded.

Faithful by construction: it runs the live bot's own scan_workflow.run_scan with the growth profile's settings, on a
copy of the profile whose universe is the rule list, against a pretend trade account. The only differences:
  - price bars and dividends come from Yahoo (never spends the Tiger quota the live scan depends on);
  - approved instructions are "filled" at the scan price with a $2.98 commission;
  - no shorting, no self-improvement pauses, and names without a cached sector tag get no sector tilt.
It never imports order_execution and its trade client has no way to place an order.
"""
import dataclasses
import json
import os
import time
import urllib.request
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from types import SimpleNamespace
from typing import Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

import pandas as pd

from portfolio_profiles import GROWTH_PROFILE, DIVIDEND_PROFILE, effective_universe
from scan_settings import load_scan_settings
from scan_workflow import run_scan
from strategy_ledger import load_or_init_ledger, apply_trade_and_snapshot, get_cash_reserve
from universe import UniverseEntry

POOL_SIZE = 30
VOLUME_DAYS = 126
MIN_VOLUME_DAYS = 100
COMMISSION = 2.98
NEW_YORK = ZoneInfo("America/New_York")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"}
SP500_PAGE = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"


# ---------------- data (network) ----------------
class _Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables, self.row, self.cell, self.inside = [], None, None, False

    def handle_starttag(self, tag, attrs):
        if tag == "table" and "wikitable" in (dict(attrs).get("class") or ""):
            self.tables.append([])
            self.inside = True
        elif self.inside and tag == "tr":
            self.row = []
        elif self.inside and tag in ("td", "th"):
            self.cell = []

    def handle_endtag(self, tag):
        if tag == "table":
            self.inside = False
        elif self.inside and tag == "tr" and self.row is not None:
            self.tables[-1].append(self.row)
            self.row = None
        elif self.inside and tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append("".join(self.cell).strip())
            self.cell = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)


def parse_members(html: str) -> List[str]:
    """Pure. Current S&P 500 tickers (Yahoo form, BRK.B -> BRK-B) from the Wikipedia constituents table."""
    parser = _Tables()
    parser.feed(html)
    if not parser.tables:
        return []
    return [row[0].replace(".", "-") for row in parser.tables[0][1:] if row and row[0]]


def fetch_members() -> List[str]:
    with urllib.request.urlopen(urllib.request.Request(SP500_PAGE, headers={"User-Agent": "options-agent"}), timeout=30) as r:
        return parse_members(r.read().decode("utf-8"))


def fetch_history(symbol: str) -> dict:
    """{"bars": [(iso_date, close, volume), ...], "dividends": [(iso_date, amount), ...]} from Yahoo, ~2 years."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=2y&interval=1d&events=div"
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        result = json.loads(r.read().decode("utf-8"))["chart"]["result"][0]
    offset = result["meta"].get("gmtoffset", 0)
    day = lambda ts: datetime.fromtimestamp(ts + offset, timezone.utc).date().isoformat()
    quote = result["indicators"]["quote"][0]
    bars = [(day(t), c, v or 0) for t, c, v in zip(result.get("timestamp", []), quote["close"], quote["volume"]) if c is not None]
    divs = [(day(d["date"]), d["amount"]) for d in ((result.get("events") or {}).get("dividends") or {}).values()]
    return {"bars": bars, "dividends": sorted(divs)}


# ---------------- the rule list (pure) ----------------
def quarter_of(day: date) -> str:
    return f"{day.year}Q{(day.month - 1) // 3 + 1}"


def rank_pool(histories: Dict[str, dict], today: date, size: int = POOL_SIZE) -> List[str]:
    """The `size` names with the highest average dollar volume over the last VOLUME_DAYS completed sessions."""
    traded = {}
    for symbol, h in histories.items():
        done = [b for b in h["bars"] if b[0] < today.isoformat()][-VOLUME_DAYS:]
        if len(done) >= MIN_VOLUME_DAYS:
            traded[symbol] = sum(close * volume for _, close, volume in done) / len(done)
    return sorted(traded, key=traded.get, reverse=True)[:size]


def build_pool(today: date, members_fn=fetch_members, history_fn=fetch_history, pause: float = 0.15) -> List[str]:
    """Network: the quarter's rule list. Raises if too little data came back to trust the ranking."""
    dividend_names = {e.symbol for e in effective_universe(DIVIDEND_PROFILE)}
    members = [s for s in members_fn() if s not in dividend_names]
    if len(members) < 400:
        raise RuntimeError(f"only {len(members)} index members read")
    histories = {}
    for symbol in members:
        try:
            histories[symbol] = history_fn(symbol)
        except Exception:
            pass
        time.sleep(pause)
    if len(histories) < 0.9 * len(members):
        raise RuntimeError(f"price data for only {len(histories)} of {len(members)} members")
    return rank_pool(histories, today)


# ---------------- pretend broker ----------------
class ShadowQuoteClient:
    """Just enough of Tiger's QuoteClient for run_scan, served from already-fetched Yahoo histories."""

    def __init__(self, histories: Dict[str, dict]):
        self.histories = histories

    def get_bars(self, symbols, period=None, limit=251, **kwargs):
        rows = []
        for symbol in symbols:
            for day, close, _ in self.histories.get(symbol, {}).get("bars", [])[-limit:]:
                ts = datetime.fromisoformat(day + "T17:00:00+00:00").timestamp()
                rows.append({"symbol": symbol, "time": int(ts * 1000), "close": close})
        return pd.DataFrame(rows)

    def get_corporate_dividend(self, symbols, market=None, begin_date=None, end_date=None):
        rows = [{"symbol": s, "execute_date": d, "amount": a}
                for s in symbols for d, a in self.histories.get(s, {}).get("dividends", [])
                if (not begin_date or d >= begin_date) and (not end_date or d <= end_date)]
        return pd.DataFrame(rows)

    def get_trade_metas(self, symbols):
        return pd.DataFrame()      # US names: one share per lot


class ShadowTradeClient:
    """Reports the pretend positions. Deliberately has no order methods."""

    def __init__(self, positions: Dict[str, dict]):
        self.positions = positions

    def get_positions(self):
        return [SimpleNamespace(contract=SimpleNamespace(symbol=s), quantity=p["quantity"], average_cost=p["average_cost"])
                for s, p in self.positions.items()]


def apply_fills(positions: Dict[str, dict], cash: float, instructions, day: str):
    """Pure. Fill sells first, then buys (never beyond cash), at the instruction's own price; $2.98 each.
    Returns (positions, cash_delta, trades)."""
    positions = {s: dict(p) for s, p in positions.items()}
    start, trades = cash, []
    for instr in sorted(instructions, key=lambda i: i.action != "SELL"):
        price = instr.notional / instr.quantity
        held = positions.get(instr.symbol, {"quantity": 0, "average_cost": 0.0})
        if instr.action == "SELL":
            qty = min(instr.quantity, held["quantity"])
            if qty <= 0:
                continue
            cash += qty * price - COMMISSION
            held["quantity"] -= qty
        else:
            qty = min(instr.quantity, int(max(cash - COMMISSION, 0) / price))
            if qty <= 0:
                continue
            cash -= qty * price + COMMISSION
            held["average_cost"] = (held["average_cost"] * held["quantity"] + price * qty) / (held["quantity"] + qty)
            held["quantity"] += qty
        if held["quantity"]:
            positions[instr.symbol] = held
        else:
            positions.pop(instr.symbol, None)
        trades.append({"date": day, "action": instr.action, "symbol": instr.symbol, "quantity": qty,
                       "price": round(price, 4), "reason": instr.reason})
    return positions, cash - start, trades


# ---------------- state ----------------
def load_state(path: str) -> dict:
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_state(path: str, state: dict) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def shadow_profile(pool: List[str], ledger_path: str, capital_cap: float, max_trades: int):
    nowhere = os.path.join(os.path.dirname(ledger_path), "shadow_unused.json")   # never written: no extras, no pauses
    return dataclasses.replace(
        GROWTH_PROFILE,
        name="growth_shadow",
        universe=[UniverseEntry(s, "US", "USD", "", "satellite") for s in pool],
        extra_universe_path=nowhere, paused_symbols_path=nowhere, ledger_path=ledger_path,
        core_switch=None, allow_short=False,
        risk_config=dataclasses.replace(GROWTH_PROFILE.risk_config, max_capital_at_risk=capital_cap,
                                        max_concurrent_positions=max_trades),
    )


def run_shadow(
    *, state_path: str, ledger_path: str, live_cash: float, live_positions: Dict[str, int],
    live_reset_dates: List[str] = (), today: Optional[date] = None,
    members_fn: Callable = fetch_members, history_fn: Callable = fetch_history, pause: float = 0.15,
) -> dict:
    """
    One day of the shadow test. live_cash / live_positions describe the REAL growth book, so both sides are marked at
    the same prices at the same moment. Returns a short result dict; writes only the shadow state and ledger.
    Does nothing on a day the US market did not trade, or twice on the same day.
    """
    today = today or datetime.now(NEW_YORK).date()
    iso = today.isoformat()
    state = load_state(state_path)
    if state.get("last_run") == iso:
        return {"ran": False, "why": "already recorded today"}
    spy = history_fn("SPY")["bars"]
    if not spy or spy[-1][0] != iso:
        return {"ran": False, "why": "US market did not trade today"}

    notes = []
    if state.get("pool_quarter") != quarter_of(today) or not state.get("pool"):
        try:
            state["pool"] = build_pool(today, members_fn, history_fn, pause)
            state["pool_quarter"] = quarter_of(today)
        except Exception as e:
            if not state.get("pool"):
                return {"ran": False, "why": f"could not build the rule list ({type(e).__name__}: {e})"}
            notes.append(f"kept last quarter's list ({type(e).__name__}: {e})")

    positions = state.get("positions", {})
    histories = {}
    for symbol in sorted(set(state["pool"]) | set(positions) | set(live_positions)):
        try:
            histories[symbol] = history_fn(symbol)
        except Exception as e:
            notes.append(f"{symbol}: no price ({type(e).__name__})")
        time.sleep(pause)
    price = {s: h["bars"][-1][1] for s, h in histories.items() if h["bars"]}

    live_value = live_cash + sum(q * price[s] for s, q in live_positions.items() if s in price)
    if any(s not in price for s in live_positions):
        return {"ran": False, "why": "no price for a live holding; skipped rather than record a wrong comparison"}

    if not state.get("start_date"):
        # start level with the real book: same money, all cash
        state.update({"start_date": iso, "start_capital": round(live_value, 2), "positions": {}, "trades": [], "history": []})
        positions = {}
        with open(ledger_path, "w", encoding="utf-8") as f:
            json.dump({"cash_reserve": live_value, "history": [{"date": iso, "capital": live_value}]}, f, indent=2)

    settings = load_scan_settings(GROWTH_PROFILE.scan_settings_path, default_capital=GROWTH_PROFILE.initial_capital)
    ledger = load_or_init_ledger(ledger_path, state["start_capital"])
    # names held but no longer on the list stay scoreable, exactly as a held name in the live list would be
    pool = list(dict.fromkeys(state["pool"] + list(positions)))
    profile = shadow_profile(pool, ledger_path, settings.capital, settings.max_concurrent_trades)
    result = run_scan(ShadowQuoteClient(histories), ShadowTradeClient(positions), profile,
                      execute_threshold_pct=settings.execute_threshold_pct,
                      shortlist_threshold_pct=settings.shortlist_threshold_pct)

    positions, cash_delta, trades = apply_fills(positions, get_cash_reserve(ledger), result.approved_instructions, iso)
    invested = sum(p["quantity"] * price.get(s, p["average_cost"]) for s, p in positions.items())
    ledger = apply_trade_and_snapshot(ledger_path, cash_delta=cash_delta, positions_value_now=invested, as_of=iso)
    shadow_value = ledger["cash_reserve"] + invested

    last = state["history"][-1]["date"] if state["history"] else state["start_date"]
    state["history"].append({"date": iso, "shadow": round(shadow_value, 2), "live": round(live_value, 2),
                             "live_reset": any(last < d <= iso for d in live_reset_dates)})
    state.update({"positions": positions, "last_run": iso, "live_holdings": dict(live_positions),
                  "trades": (state.get("trades", []) + trades)[-200:], "notes": notes[-10:]})
    save_state(state_path, state)
    return {"ran": True, "trades": trades, "shadow": shadow_value, "live": live_value, "notes": notes}


def summary(state: dict) -> Optional[dict]:
    """Pure. What the dashboard shows: both returns since the start (a live capital reset is skipped, not counted)."""
    history = state.get("history") or []
    if not history:
        return {"started": False, "pool": state.get("pool", [])}
    start = state["start_capital"]
    shadow_pct = [h["shadow"] / start - 1 for h in history]
    live_pct, factor, previous = [], 1.0, start
    for h in history:
        if not h.get("live_reset") and previous > 0:
            factor *= h["live"] / previous
        previous = h["live"]
        live_pct.append(factor - 1)
    return {
        "started": True, "start_date": state["start_date"], "start_capital": start, "days": len(history),
        "dates": [h["date"] for h in history], "shadow_pct": shadow_pct, "live_pct": live_pct,
        "shadow_value": history[-1]["shadow"], "live_value": history[-1]["live"],
        "shadow_holdings": {s: p["quantity"] for s, p in state.get("positions", {}).items()},
        "live_holdings": state.get("live_holdings", {}),
        "trade_count": len(state.get("trades", [])), "trades": state.get("trades", [])[-6:][::-1],
        "pool": state.get("pool", []), "pool_quarter": state.get("pool_quarter"), "last_run": state.get("last_run"),
    }

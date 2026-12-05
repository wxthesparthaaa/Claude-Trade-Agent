"""
Pure numbers behind the main dashboard: weekly gain, win rate, and a check that
the bot's own records agree with what the broker actually holds. No network,
no file writes.
"""
from datetime import date, timedelta
from typing import Dict, Iterable, List, Optional


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def weekly_gains(history: List[dict], today: date, weeks: int = 12) -> List[dict]:
    """
    Gain per calendar week (Monday-Sunday), oldest first, for the last `weeks`
    weeks that the ledger covers, including the current partial week.

    history is the ledger's own list of {"date", "capital", "type"?}. A "reset"
    entry is money being re-anchored, not trading, so it only moves the
    baseline. pct is time-weighted (the product of entry-to-entry ratios, resets
    skipped); pnl is the matching dollar change; base is the capital the week
    started from. A week with no entries is a flat 0 on the carried capital.
    """
    buckets: Dict[date, dict] = {}
    carried: Dict[date, float] = {}   # capital standing at the end of each week that has entries
    previous = None
    first_week = None
    for entry in history:
        day = date.fromisoformat(entry["date"])
        week = _monday(day)
        capital = entry["capital"]
        first_week = week if first_week is None else min(first_week, week)
        if previous is None or entry.get("type") == "reset":
            previous = capital
            carried[week] = capital
            continue
        bucket = buckets.setdefault(week, {"pnl": 0.0, "factor": 1.0, "base": previous})
        bucket["pnl"] += capital - previous
        if previous > 0:
            bucket["factor"] *= capital / previous
        previous = capital
        carried[week] = capital

    if first_week is None:
        return []
    this_week = _monday(today)
    start = max(first_week, this_week - timedelta(weeks=weeks - 1))
    standing = None
    for week in sorted(carried):
        if week < start:
            standing = carried[week]

    series = []
    week = start
    while week <= this_week:
        bucket = buckets.get(week)
        if bucket:
            pnl, pct, base = bucket["pnl"], bucket["factor"] - 1.0, bucket["base"]
        else:
            base = carried.get(week, standing) or 0.0
            pnl, pct = 0.0, 0.0
        standing = carried.get(week, standing)
        series.append({
            "week": week.isoformat(), "label": f"{week.day} {week.strftime('%b')}",
            "pnl": round(pnl, 2), "pct": round(pct, 6), "base": round(base, 2),
        })
        week += timedelta(weeks=1)
    return series


def combine_weekly(series_list: Iterable[List[dict]]) -> List[dict]:
    """Adds several portfolios week by week: dollars add; pct is total dollars over total starting capital."""
    totals: Dict[str, dict] = {}
    for series in series_list:
        for row in series:
            t = totals.setdefault(row["week"], {"week": row["week"], "label": row["label"], "pnl": 0.0, "base": 0.0})
            t["pnl"] += row["pnl"]
            t["base"] += row["base"]
    out = []
    for week in sorted(totals):
        t = totals[week]
        out.append({**t, "pnl": round(t["pnl"], 2), "base": round(t["base"], 2),
                    "pct": round(t["pnl"] / t["base"], 6) if t["base"] > 0 else 0.0})
    return out


def trade_record(entries: Iterable) -> dict:
    """Win rate over CLOSED journal entries that have a realized P&L. rate is None with no closed trades."""
    pnls = [e.realized_pnl for e in entries if e.status == "CLOSED" and e.realized_pnl is not None]
    wins = sum(p > 0 for p in pnls)
    return _record(wins, len(pnls), sum(pnls))


def combine_records(records: Iterable[dict]) -> dict:
    records = list(records)
    return _record(sum(r["wins"] for r in records), sum(r["closed"] for r in records),
                   sum(r["realized"] for r in records))


def _record(wins: int, closed: int, realized: float) -> dict:
    return {"wins": wins, "losses": closed - wins, "closed": closed,
            "rate": wins / closed if closed else None, "realized": round(realized, 2)}


def unbacked_positions(entries: Iterable, positions: Iterable[dict], since: Optional[str] = None) -> List[str]:
    """Symbols the journal still shows OPEN that the broker does not hold at all -- the sign that an order was
    recorded as filled when it was not, or was closed outside the bot. Capital figures are then unreliable.
    `since` is the last capital reset: a reset re-anchors cash, so older leftovers no longer distort capital."""
    held = {p["symbol"] for p in positions if p.get("quantity")}
    return sorted({e.symbol for e in entries
                   if e.status == "OPEN" and (since is None or e.opened_at[:10] >= since)} - held)

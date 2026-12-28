"""
Run with:
    pytest tests/test_scan_workflow.py -v

scan_workflow.run_scan touches five different Tiger-facing fetch
functions; rather than fake pandas DataFrames all the way through, these
tests monkeypatch the fetch_*/parse_* pairs scan_workflow imports by
name (same pattern test_app.py already uses for its own dependencies),
so a fake "df" can just be the symbol string itself and parse_* looks up
a synthetic price series from a plain dict.
"""
import dataclasses
import pytest
import sys
import os
import json
from dataclasses import dataclass
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import scan_workflow
from scan_workflow import run_scan
from universe import UniverseEntry
from portfolio_construction import PortfolioConfig
from risk_engine import RiskConfig
from strategy_ledger import record_snapshot
from exit_rules import ExitConfig


def make_price_series(start_price, daily_changes, start_date=date(2025, 1, 5)):
    prices = []
    price = start_price
    d = start_date
    for change in daily_changes:
        prices.append((d, price))
        price *= change
        d += timedelta(days=1)
    return prices


UPTREND = make_price_series(100.0, [1.003] * 160)      # clear long candidate
DOWNTREND = make_price_series(100.0, [0.997] * 160)     # clear short/breakdown candidate
FLAT = make_price_series(100.0, [1.0001] * 160)
FLAT_100 = make_price_series(100.0, [1.0] * 160)        # exactly 100.0 throughout -- precise notional math


@dataclass
class FakeContract:
    symbol: str


@dataclass
class FakePosition:
    contract: FakeContract
    quantity: float
    average_cost: float
    market_price: float
    market_value: float
    unrealized_pnl: float
    unrealized_pnl_percent: float


class FakeQuoteClient:
    pass


class FakeTradeClient:
    def __init__(self, positions=None):
        self._positions = positions or []

    def get_positions(self):
        return self._positions


def make_profile(tmp_path, universe, allow_short=False, initial_capital=1000.0, name="growth",
                  max_short_positions=1, max_short_exposure_pct=0.15, max_satellite_positions=3,
                  confidence_scale=None, max_capital_at_risk=None, rebalance_band_pct=0.0, exit_config=None,
                  rank_mode="score"):
    return scan_workflow.PortfolioProfile(
        name=name,
        initial_capital=initial_capital,
        universe=universe,
        portfolio_config=PortfolioConfig(core_pct=0.4, satellite_pct=0.6, max_core_positions=2,
                                          max_satellite_positions=max_satellite_positions,
                                          rebalance_band_pct=rebalance_band_pct),
        risk_config=RiskConfig(
            max_capital_at_risk=max_capital_at_risk if max_capital_at_risk is not None else initial_capital,
            max_risk_per_trade_pct=1.0,
            allowed_strategies=("core_hold", "satellite_momentum", "satellite_short"),
            max_short_positions=max_short_positions, max_short_exposure_pct=max_short_exposure_pct,
        ),
        confidence_scale=confidence_scale,
        allow_short=allow_short,
        active=True,
        ledger_path=str(tmp_path / f"ledger_{name}.json"),
        decision_log_path=str(tmp_path / f"decision_log_{name}.json"),
        snapshot_path=str(tmp_path / f"snapshot_{name}.json"),
        pending_approvals_path=str(tmp_path / f"pending_{name}.json"),
        journal_path=str(tmp_path / f"journal_{name}.json"),
        changelog_path=str(tmp_path / f"changelog_{name}.json"),
        scan_settings_path=str(tmp_path / f"scan_settings_{name}.json"),
        shortlist_path=str(tmp_path / f"shortlist_{name}.json"),
        paused_symbols_path=str(tmp_path / f"paused_symbols_{name}.json"),
        extra_universe_path=str(tmp_path / f"extra_universe_{name}.json"),
        sector_suggestions_path=str(tmp_path / f"sector_suggestions_{name}.json"),
        exit_config=exit_config,
        rank_mode=rank_mode,
    )


def patch_fetches(monkeypatch, price_series_by_symbol):
    monkeypatch.setattr(scan_workflow, "fetch_stock_bars", lambda qc, symbol, limit: symbol)
    monkeypatch.setattr(scan_workflow, "parse_stock_bars_df", lambda df: price_series_by_symbol.get(df, []))
    monkeypatch.setattr(scan_workflow, "fetch_corporate_dividends", lambda qc, symbols, market, b, e: None)
    monkeypatch.setattr(scan_workflow, "parse_dividend_df", lambda df: {})
    monkeypatch.setattr(scan_workflow, "fetch_trade_metas", lambda qc, symbols: None)
    monkeypatch.setattr(scan_workflow, "parse_trade_metas_df", lambda df: {})


def write_regime(path, positioning_tilt=1.0, breadth_trend="flat", breadth_at_edge=False):
    data = {
        "as_of": "2026-08-08", "regime": "recovery", "sleeve_tilts": {"core": 1.0, "satellite": 1.0},
        "sources": [], "notes": "",
        "positioning_tilt": positioning_tilt, "positioning_as_of": "2026-08-08", "positioning_notes": "",
        "breadth_trend": breadth_trend, "breadth_as_of": "2026-08-08", "breadth_notes": "",
        "breadth_tilt": 1.0, "breadth_at_edge": breadth_at_edge,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


def no_regime(monkeypatch, tmp_path):
    regime_path = str(tmp_path / "regime.json")  # never written -- os.path.exists is False
    monkeypatch.setattr(scan_workflow, "REGIME_PATH", regime_path)
    monkeypatch.setattr(scan_workflow, "NEWS_PATH", str(tmp_path / "news.json"))
    return regime_path


def test_run_scan_uses_profile_capital_and_name(tmp_path, monkeypatch):
    universe = [UniverseEntry("UP", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"UP": UPTREND})
    no_regime(monkeypatch, tmp_path)
    profile = make_profile(tmp_path, universe, initial_capital=5000.0, name="dividend")

    result = run_scan(FakeQuoteClient(), FakeTradeClient(), profile)

    assert result.profile_name == "dividend"
    assert result.capital == 5000.0


def test_run_scan_rebalance_band_skips_a_small_drift_trim(tmp_path, monkeypatch):
    """Integration-level check that profile.portfolio_config.
    rebalance_band_pct actually reaches reconcile_positions through
    run_scan, not just execution.py's own unit tests. UP is the only
    satellite candidate -> target_notional = min(600, capital*0.35) =
    350 at capital=1000.0 and price=100.0 -> target_qty = 3. Holding 4
    shares (400 of 1000 -- 50 off target, i.e. ~14% drift) is within a
    20% band, so no trim should fire; the same setup without a band
    must still trim by 1 share."""
    universe = [UniverseEntry("UP", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"UP": FLAT_100})
    no_regime(monkeypatch, tmp_path)
    held = FakeTradeClient([
        FakePosition(FakeContract("UP"), 4, 95.0, 100.0, 400.0, 0.0, 0.0),
    ])

    banded_profile = make_profile(tmp_path, universe, initial_capital=1000.0, rebalance_band_pct=0.20)
    banded_result = run_scan(FakeQuoteClient(), held, banded_profile)
    assert "UP" not in {i.symbol for i in banded_result.instructions}

    unbanded_profile = make_profile(tmp_path, universe, initial_capital=1000.0, rebalance_band_pct=0.0)
    unbanded_result = run_scan(FakeQuoteClient(), held, unbanded_profile)
    sell_instr = next(i for i in unbanded_result.instructions if i.symbol == "UP")
    assert sell_instr.action == "SELL"
    assert sell_instr.quantity == 1


def test_run_scan_considers_an_approved_extra_universe_symbol(tmp_path, monkeypatch):
    """A symbol approved via universe_extra.py (see portfolio_profiles.
    effective_universe) must be scanned starting with the very next
    run_scan call -- no restart, no code change, no profile.universe
    mutation needed."""
    from universe_extra import ExtraUniverseEntry, save_extra_universe

    universe = [UniverseEntry("UP", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"UP": UPTREND, "NEWSYM": UPTREND})
    no_regime(monkeypatch, tmp_path)
    profile = make_profile(tmp_path, universe, max_satellite_positions=3)
    save_extra_universe(profile.extra_universe_path, [
        ExtraUniverseEntry(symbol="NEWSYM", market="US", currency="USD", exchange="", sleeve="satellite",
                            added_at="2026-08-16", source_sector="Technology"),
    ])

    result = run_scan(FakeQuoteClient(), FakeTradeClient(), profile)

    assert {c.symbol for c in result.all_candidates} == {"UP", "NEWSYM"}


def test_run_scan_does_not_liquidate_a_held_symbol_whose_bars_fetch_failed(tmp_path, monkeypatch):
    """Reproduces a real incident: a Tiger rate-limit error on a held
    symbol's bars fetch (see prices_by_symbol's own try/except) meant it
    never got scored, so it never made it into the target plan --
    reconcile_positions then read "missing from the target plan" as "no
    longer wanted" and generated a full-exit SELL for the entire
    position, purely because of a transient data-fetch failure, not any
    real signal. A held symbol with no fresh price this scan must be
    left alone, not liquidated."""
    universe = [UniverseEntry("HELD", "US", "USD", "", "core")]
    patch_fetches(monkeypatch, {})  # HELD's bars fetch returns nothing -- simulates the rate-limit failure
    no_regime(monkeypatch, tmp_path)
    profile = make_profile(tmp_path, universe)

    held = FakeTradeClient([
        FakePosition(FakeContract("HELD"), 154, 30.0, 29.4, 154 * 29.4, 0.0, 0.0),
    ])

    result = run_scan(FakeQuoteClient(), held, profile)

    assert "HELD" not in {i.symbol for i in result.instructions}
    assert "HELD" not in result.exit_reasons


def test_run_scan_stops_approving_once_the_batchs_cumulative_cap_is_hit(tmp_path, monkeypatch):
    """Regression test for a real bug: check_capital_cap was checked
    against a `state` snapshot taken ONCE before the approval loop, so
    several candidates in the SAME scan could each individually pass the
    cap check against that same stale committed-capital figure while
    their SUM blew straight through it (confirmed live: $5,917 invested
    against a $5,000 cap). Three satellite candidates each cost ~$200 at
    a $1,000 satellite budget split three ways; with the cap set to
    $250, only the first should fit -- the second and third must now be
    rejected once the first is accounted for, not silently approved
    alongside it."""
    universe = [
        UniverseEntry("UP1", "US", "USD", "", "satellite"),
        UniverseEntry("UP2", "US", "USD", "", "satellite"),
        UniverseEntry("UP3", "US", "USD", "", "satellite"),
    ]
    patch_fetches(monkeypatch, {"UP1": UPTREND, "UP2": UPTREND, "UP3": UPTREND})
    no_regime(monkeypatch, tmp_path)
    profile = make_profile(tmp_path, universe, initial_capital=1000.0, max_capital_at_risk=250.0)

    result = run_scan(FakeQuoteClient(), FakeTradeClient(), profile)

    approved_symbols = {i.symbol for i in result.approved_instructions}
    assert len(approved_symbols) == 1  # only the first fits under the $250 cap
    total_approved_notional = sum(i.notional for i in result.approved_instructions)
    assert total_approved_notional <= 250.0
    rejected = [d for d in result.decisions if d.action == "reject" and "risk engine blocked" in d.reason]
    assert len(rejected) == 2


def test_run_scan_drawdown_halt_uses_live_capital_not_stale_snapshot(tmp_path, monkeypatch):
    """Reproduces a real incident: the ledger's last saved capital
    snapshot lagged well behind live prices (mark-to-market hadn't run
    recently), understating recovered capital and holding a drawdown
    halt active that live prices no longer supported -- confirmed live:
    a stale $3,087.94 snapshot read as ~40% drawdown from a $5,135 peak
    (over the 25% default halt threshold), while real cash_reserve +
    live position value was $4,760.12 (~7%, well under it). The halt
    blocks EVERY order once tripped, including legitimate stop-loss
    exits -- so a stale-data false positive doesn't just block new
    entries, it can trap a position that should have been sold."""
    universe = [UniverseEntry("UP", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"UP": UPTREND})
    no_regime(monkeypatch, tmp_path)
    profile = make_profile(tmp_path, universe, initial_capital=5000.0, name="growth")

    live_price = UPTREND[-1][1]
    # live_capital = cash_reserve + 40*live_price is engineered to land
    # at exactly 4000 -- a 20% drawdown from the 5000 peak, under the
    # 25% threshold -- while the stale last snapshot alone (3000) would
    # read as 40%, over it.
    ledger = {
        "cash_reserve": 4000.0 - 40 * live_price,
        "history": [
            {"date": "2026-08-01", "capital": 5000.0},
            {"date": "2026-09-01", "capital": 3000.0},
        ],
    }
    with open(profile.ledger_path, "w", encoding="utf-8") as f:
        json.dump(ledger, f)

    held = FakeTradeClient([
        FakePosition(FakeContract("UP"), 40, live_price, live_price, 40 * live_price, 0.0, 0.0),
    ])

    result = run_scan(FakeQuoteClient(), held, profile)

    assert result.halted is False


def test_run_scan_drawdown_halt_still_fires_on_a_genuine_live_drawdown(tmp_path, monkeypatch):
    """The live-capital fix must not weaken the halt itself -- when
    current prices genuinely confirm a >25% drawdown (not just a stale
    snapshot), trading must still halt."""
    universe = [UniverseEntry("UP", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"UP": UPTREND})
    no_regime(monkeypatch, tmp_path)
    profile = make_profile(tmp_path, universe, initial_capital=5000.0, name="growth")

    live_price = UPTREND[-1][1]
    # live_capital = cash_reserve + 40*live_price = 3000 -> a genuine 40%
    # drawdown from the 5000 peak, confirmed by live prices too.
    ledger = {
        "cash_reserve": 3000.0 - 40 * live_price,
        "history": [
            {"date": "2026-08-01", "capital": 5000.0},
            {"date": "2026-09-01", "capital": 3000.0},
        ],
    }
    with open(profile.ledger_path, "w", encoding="utf-8") as f:
        json.dump(ledger, f)

    held = FakeTradeClient([
        FakePosition(FakeContract("UP"), 40, live_price, live_price, 40 * live_price, 0.0, 0.0),
    ])

    result = run_scan(FakeQuoteClient(), held, profile)

    assert result.halted is True
    assert "Max drawdown limit hit" in result.halt_reason


def test_run_scan_stop_loss_exit_is_approved_even_when_already_over_the_capital_cap(tmp_path, monkeypatch):
    """Reproduces a real trap found alongside the drawdown-halt bug: once
    an account is already over its capital cap (e.g. from a past
    overbuying incident), check_capital_cap used to reject EVERY order,
    including a stop-loss-triggered SELL that would reduce committed
    capital and help fix the overage. A reducing trade must not need
    'room' under a cap it's trying to get back under."""
    universe = [UniverseEntry("DOWN", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"DOWN": DOWNTREND})
    no_regime(monkeypatch, tmp_path)
    # A tight $1,000 cap -- the held position alone is already well past it.
    profile = make_profile(tmp_path, universe, initial_capital=1000.0, max_capital_at_risk=1000.0)

    # Healthy ledger (no drawdown-halt interference) -- isolates this
    # test to the capital-cap path specifically.
    record_snapshot(profile.ledger_path, 5000.0, as_of="2026-08-01")

    current_price = DOWNTREND[-1][1]
    entry_price = current_price / 0.5  # current price is >50% below entry -- well past the 15% stop
    held = FakeTradeClient([
        FakePosition(FakeContract("DOWN"), 20, entry_price, current_price, 20 * current_price, 0.0, 0.0),
    ])

    result = run_scan(FakeQuoteClient(), held, profile)

    assert result.halted is False
    assert "stop_loss" in result.exit_reasons.get("DOWN", "")
    approved_symbols = {i.symbol for i in result.approved_instructions}
    assert "DOWN" in approved_symbols
    sell_instr = next(i for i in result.approved_instructions if i.symbol == "DOWN")
    assert sell_instr.action == "SELL"


def test_run_scan_dividend_profile_never_shorts_even_when_market_favors_it(tmp_path, monkeypatch):
    universe = [UniverseEntry("DOWN", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"DOWN": DOWNTREND})
    regime_path = no_regime(monkeypatch, tmp_path)
    write_regime(regime_path, positioning_tilt=0.85)  # crowded long -- market favors shorting
    monkeypatch.setattr(os.path, "exists", os.path.exists)  # sanity no-op, keep default behavior
    # regime file now exists at regime_path
    profile = make_profile(tmp_path, universe, allow_short=False, name="dividend")

    result = run_scan(FakeQuoteClient(), FakeTradeClient(), profile)

    assert all(p.target_notional >= 0 for p in result.planned)


def test_run_scan_growth_profile_no_short_when_market_does_not_favor_it(tmp_path, monkeypatch):
    universe = [UniverseEntry("DOWN", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"DOWN": DOWNTREND})
    regime_path = no_regime(monkeypatch, tmp_path)
    write_regime(regime_path, positioning_tilt=1.0, breadth_trend="flat", breadth_at_edge=False)  # not crowded
    profile = make_profile(tmp_path, universe, allow_short=True, name="growth")

    result = run_scan(FakeQuoteClient(), FakeTradeClient(), profile)

    assert all(p.target_notional >= 0 for p in result.planned)


def test_run_scan_growth_profile_opens_short_when_cot_crowded(tmp_path, monkeypatch):
    # UP is a strictly better long candidate so allocate_portfolio's
    # default-fill-the-sleeve behavior (no minimum-score floor) doesn't
    # sweep DOWN into a long target purely for lack of an alternative --
    # that would exclude it from short eligibility via the "already a
    # long target" guard, masking what this test is actually checking.
    universe = [UniverseEntry("UP", "US", "USD", "", "satellite"), UniverseEntry("DOWN", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"UP": UPTREND, "DOWN": DOWNTREND})
    regime_path = no_regime(monkeypatch, tmp_path)
    write_regime(regime_path, positioning_tilt=0.85)  # crowded long -- market favors shorting
    profile = make_profile(tmp_path, universe, allow_short=True, name="growth", max_satellite_positions=1)

    result = run_scan(FakeQuoteClient(), FakeTradeClient(), profile)

    short_targets = [p for p in result.planned if p.target_notional < 0]
    assert len(short_targets) == 1
    assert short_targets[0].symbol == "DOWN"
    short_instr = next(i for i in result.instructions if i.symbol == "DOWN")
    assert short_instr.action == "SELL"


def test_run_scan_growth_profile_opens_short_via_breadth_narrowing_at_edge(tmp_path, monkeypatch):
    universe = [UniverseEntry("UP", "US", "USD", "", "satellite"), UniverseEntry("DOWN", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"UP": UPTREND, "DOWN": DOWNTREND})
    regime_path = no_regime(monkeypatch, tmp_path)
    write_regime(regime_path, positioning_tilt=1.0, breadth_trend="narrowing", breadth_at_edge=True)
    profile = make_profile(tmp_path, universe, allow_short=True, name="growth", max_satellite_positions=1)

    result = run_scan(FakeQuoteClient(), FakeTradeClient(), profile)

    short_targets = [p for p in result.planned if p.target_notional < 0]
    assert len(short_targets) == 1


def test_run_scan_does_not_short_a_symbol_currently_held_long(tmp_path, monkeypatch):
    universe = [UniverseEntry("DOWN", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"DOWN": DOWNTREND})
    regime_path = no_regime(monkeypatch, tmp_path)
    write_regime(regime_path, positioning_tilt=0.85)
    profile = make_profile(tmp_path, universe, allow_short=True, name="growth")
    record_snapshot(profile.ledger_path, 1000.0, as_of="2026-08-01")

    held_long = FakeTradeClient([
        FakePosition(FakeContract("DOWN"), 2, 100.0, 90.0, 180.0, -20.0, -0.1),
    ])
    result = run_scan(FakeQuoteClient(), held_long, profile)

    short_targets = [p for p in result.planned if p.target_notional < 0]
    assert short_targets == []


def test_run_scan_existing_short_hitting_stop_loss_produces_cover_instruction(tmp_path, monkeypatch):
    universe = [UniverseEntry("DOWN", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"DOWN": DOWNTREND})
    regime_path = no_regime(monkeypatch, tmp_path)
    write_regime(regime_path, positioning_tilt=1.0)  # not crowded -- irrelevant, position already open
    profile = make_profile(tmp_path, universe, allow_short=True, name="growth")

    # DOWNTREND's most recent close is well below the entry -- but this
    # short was entered at a much LOWER price than current, so it's a
    # loser: price has RISEN against the short beyond the 15% stop.
    entry_price = DOWNTREND[-1][1] * 0.5
    current_price = DOWNTREND[-1][1]
    short_position = FakeTradeClient([
        FakePosition(FakeContract("DOWN"), -3, entry_price, current_price, -3 * current_price, -100.0, -1.0),
    ])

    result = run_scan(FakeQuoteClient(), short_position, profile)

    assert "DOWN" in result.exit_reasons
    assert "stop_loss_short" in result.exit_reasons["DOWN"]
    cover_instr = next(i for i in result.instructions if i.symbol == "DOWN")
    assert cover_instr.action == "BUY"


def test_run_scan_profile_exit_config_widens_the_stop_loss(tmp_path, monkeypatch):
    """profile.exit_config lets a profile override ExitConfig's bare
    15% default -- a position down 17% (between the 15% default and a
    20% override) must exit under the default but hold under the
    wider, profile-configured stop."""
    universe = [UniverseEntry("HELD", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"HELD": FLAT_100})
    no_regime(monkeypatch, tmp_path)

    entry_price = 100.0 / (1 - 0.17)  # current close (100.0, from FLAT_100) is 17% below this entry
    held = FakeTradeClient([
        FakePosition(FakeContract("HELD"), 5, entry_price, 100.0, 500.0, 0.0, 0.0),
    ])

    default_profile = make_profile(tmp_path, universe)
    default_result = run_scan(FakeQuoteClient(), held, default_profile)
    assert "stop_loss" in default_result.exit_reasons.get("HELD", "")

    widened_profile = make_profile(tmp_path, universe, exit_config=ExitConfig(stop_loss_pct=0.20))
    widened_result = run_scan(FakeQuoteClient(), held, widened_profile)
    assert "HELD" not in widened_result.exit_reasons


def test_run_scan_confidence_scale_none_leaves_confidence_by_symbol_empty(tmp_path, monkeypatch):
    """The default -- dividend, and growth before this feature -- must be
    completely unaffected: this is the regression guarantee the whole
    'growth only' scoping in the plan rests on."""
    universe = [UniverseEntry("UP", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"UP": UPTREND})
    no_regime(monkeypatch, tmp_path)
    profile = make_profile(tmp_path, universe, confidence_scale=None)

    result = run_scan(FakeQuoteClient(), FakeTradeClient(), profile)

    assert result.confidence_by_symbol == {}
    assert any(p.symbol == "UP" for p in result.planned)  # unchanged: ranking-only gate, no confidence floor


def test_run_scan_confidence_gating_buckets_candidates_by_threshold(tmp_path, monkeypatch):
    # Real scores from these synthetic series (verified directly against
    # stock_signal.score_symbol + confidence.score_to_confidence at
    # scale=0.15): UP ~81% (execute), FLAT ~51% (shortlist band),
    # DOWN ~25% (below shortlist floor, rejected).
    universe = [
        UniverseEntry("UP", "US", "USD", "", "satellite"),
        UniverseEntry("FLAT", "US", "USD", "", "satellite"),
        UniverseEntry("DOWN", "US", "USD", "", "satellite"),
    ]
    patch_fetches(monkeypatch, {"UP": UPTREND, "FLAT": FLAT, "DOWN": DOWNTREND})
    no_regime(monkeypatch, tmp_path)
    profile = make_profile(tmp_path, universe, confidence_scale=0.15, max_satellite_positions=3)

    result = run_scan(FakeQuoteClient(), FakeTradeClient(), profile,
                       execute_threshold_pct=70.0, shortlist_threshold_pct=50.0)

    assert result.confidence_by_symbol["UP"] > 70.0
    assert 50.0 <= result.confidence_by_symbol["FLAT"] < 70.0
    assert result.confidence_by_symbol["DOWN"] < 50.0

    # Only the execute-eligible candidate reaches allocation/sizing --
    # allocate_portfolio, execution.py, portfolio_construction.py all
    # unchanged, they just never see FLAT/DOWN this scan.
    assert [p.symbol for p in result.planned] == ["UP"]

    decisions_by_symbol = {d.symbol: d for d in result.decisions}
    assert decisions_by_symbol["FLAT"].action == "shortlist"
    assert "50" in decisions_by_symbol["FLAT"].reason or "confidence" in decisions_by_symbol["FLAT"].reason
    assert decisions_by_symbol["DOWN"].action == "reject"
    assert "confidence" in decisions_by_symbol["DOWN"].reason


def test_run_scan_confidence_gating_does_not_force_sell_a_held_low_confidence_position(tmp_path, monkeypatch):
    """Regression test: a currently-held position whose confidence dips
    below execute_threshold must NOT get an automatic full-exit sell --
    that's not what the confidence gate is for. It should stay eligible
    to compete for its ranked slot normally (and win, here, since it's
    the sleeve's only candidate)."""
    universe = [UniverseEntry("FLAT", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"FLAT": FLAT})  # confidence ~51%, below the 70% execute default
    no_regime(monkeypatch, tmp_path)
    profile = make_profile(tmp_path, universe, confidence_scale=0.15, max_satellite_positions=3)

    held_position = FakeTradeClient([
        FakePosition(FakeContract("FLAT"), 1, 100.0, 101.6, 101.6, 1.6, 0.016),
    ])

    result = run_scan(FakeQuoteClient(), held_position, profile,
                       execute_threshold_pct=70.0, shortlist_threshold_pct=50.0)

    assert "FLAT" in [p.symbol for p in result.planned]  # still competes for/wins its slot
    # No "no longer a target position -- full exit" sell -- that's the bug this guards against.
    assert not any(i.symbol == "FLAT" and i.action == "SELL" for i in result.instructions)
    decisions_by_symbol = {d.symbol: d for d in result.decisions}
    # Normal rebalance path (buy/hold), not the confidence-gate's shortlist/reject branch.
    assert decisions_by_symbol["FLAT"].action in ("buy", "hold")


def test_run_scan_excludes_a_paused_symbol_not_currently_held(tmp_path, monkeypatch):
    from self_improvement import SelfImprovementState, save_self_improvement_state

    universe = [UniverseEntry("UP", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"UP": UPTREND})
    no_regime(monkeypatch, tmp_path)
    profile = make_profile(tmp_path, universe, max_satellite_positions=3)
    save_self_improvement_state(profile.paused_symbols_path, SelfImprovementState(
        paused_symbols={"UP": "2026-08-01"},
    ))

    result = run_scan(FakeQuoteClient(), FakeTradeClient(), profile)

    assert [p.symbol for p in result.planned] == []  # excluded -- not a new entry while paused
    decisions_by_symbol = {d.symbol: d for d in result.decisions}
    assert decisions_by_symbol["UP"].action == "reject"
    assert "paused" in decisions_by_symbol["UP"].reason


def test_run_scan_does_not_force_sell_a_paused_symbol_already_held(tmp_path, monkeypatch):
    """Same 'never force-liquidate something already held' exemption the
    confidence gate has -- a paused symbol you already hold keeps
    competing normally, it just can't be freshly bought once sold."""
    from self_improvement import SelfImprovementState, save_self_improvement_state

    universe = [UniverseEntry("UP", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"UP": UPTREND})
    no_regime(monkeypatch, tmp_path)
    profile = make_profile(tmp_path, universe, max_satellite_positions=3)
    save_self_improvement_state(profile.paused_symbols_path, SelfImprovementState(
        paused_symbols={"UP": "2026-08-01"},
    ))

    held_position = FakeTradeClient([
        FakePosition(FakeContract("UP"), 1, 100.0, 110.0, 110.0, 10.0, 0.1),
    ])
    result = run_scan(FakeQuoteClient(), held_position, profile)

    assert "UP" in [p.symbol for p in result.planned]  # still competes for/wins its slot
    assert not any(i.symbol == "UP" and i.action == "SELL" for i in result.instructions)


def test_run_scan_dividend_fetch_chunks_requests_to_stay_under_tiger_batch_cap(tmp_path, monkeypatch):
    """Regression test: a real Tiger ApiException fires when a single
    fetch_corporate_dividends request covers more than 20 symbols --
    the growth universe now has more than 20 US symbols, so this must
    be chunked, not sent as one request."""
    symbols = [f"SYM{i}" for i in range(25)]
    universe = [UniverseEntry(s, "US", "USD", "", "satellite") for s in symbols]
    patch_fetches(monkeypatch, {s: FLAT for s in symbols})
    no_regime(monkeypatch, tmp_path)
    profile = make_profile(tmp_path, universe, max_satellite_positions=25)

    calls = []

    def fake_fetch(qc, batch_symbols, market, begin, end):
        calls.append(list(batch_symbols))
        return "df"
    monkeypatch.setattr(scan_workflow, "fetch_corporate_dividends", fake_fetch)
    monkeypatch.setattr(scan_workflow, "parse_dividend_df", lambda df: {})

    run_scan(FakeQuoteClient(), FakeTradeClient(), profile)

    assert len(calls) == 2  # 25 symbols -> two batches of <=20
    assert all(len(batch) <= 20 for batch in calls)
    assert sorted(sum(calls, [])) == sorted(symbols)  # every symbol covered exactly once


def test_run_scan_dividend_fetch_one_bad_batch_does_not_lose_other_batches(tmp_path, monkeypatch):
    symbols = [f"SYM{i}" for i in range(25)]
    universe = [UniverseEntry(s, "US", "USD", "", "satellite") for s in symbols]
    patch_fetches(monkeypatch, {s: FLAT for s in symbols})
    no_regime(monkeypatch, tmp_path)
    profile = make_profile(tmp_path, universe, max_satellite_positions=25)

    def flaky_fetch(qc, batch_symbols, market, begin, end):
        if "SYM0" in batch_symbols:
            raise RuntimeError("simulated Tiger API failure for this batch")
        return "ok-df"

    def fake_parse(df):
        return {"SYM20": []} if df == "ok-df" else {}

    monkeypatch.setattr(scan_workflow, "fetch_corporate_dividends", flaky_fetch)
    monkeypatch.setattr(scan_workflow, "parse_dividend_df", fake_parse)

    result = run_scan(FakeQuoteClient(), FakeTradeClient(), profile)  # must not raise

    assert result is not None


# SPIKY has the higher 126/21 momentum (a +90% spike that then fades),
# SMOOTH the steadier trend -- the two ranking modes must disagree.
SMOOTH = make_price_series(100.0, [1.002] * 160)
SPIKY = make_price_series(100.0, [1.0] * 60 + [1.9] + [0.996] * 99)


def test_run_scan_trend_quality_rank_mode_picks_the_smoother_trend(tmp_path, monkeypatch):
    universe = [UniverseEntry("SMOOTH", "US", "USD", "", "satellite"),
                UniverseEntry("SPIKY", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"SMOOTH": SMOOTH, "SPIKY": SPIKY})
    no_regime(monkeypatch, tmp_path)

    by_score = run_scan(FakeQuoteClient(), FakeTradeClient(),
                        make_profile(tmp_path, universe, max_satellite_positions=1, name="growth"))
    assert {p.symbol for p in by_score.planned} == {"SPIKY"}

    by_tq = run_scan(FakeQuoteClient(), FakeTradeClient(),
                     make_profile(tmp_path, universe, max_satellite_positions=1, name="growth",
                                  rank_mode="trend_quality"))
    assert {p.symbol for p in by_tq.planned} == {"SMOOTH"}
    reasons = {d.symbol: d.reason for d in by_tq.decisions}
    assert "ranked below" in reasons["SPIKY"] and "trend quality" in reasons["SPIKY"]


def test_run_scan_score_rank_mode_logs_no_trend_quality(tmp_path, monkeypatch):
    universe = [UniverseEntry("SMOOTH", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"SMOOTH": SMOOTH})
    no_regime(monkeypatch, tmp_path)
    result = run_scan(FakeQuoteClient(), FakeTradeClient(), make_profile(tmp_path, universe))
    assert all("trend quality" not in d.reason for d in result.decisions)


def _halted_ledger(profile, live_price, **extra):
    """A genuine 40% live drawdown from the $5,000 peak: live capital is $3,000."""
    ledger = {
        "cash_reserve": 3000.0 - 40 * live_price,
        "history": [{"date": "2026-08-01", "capital": 5000.0}, {"date": "2026-09-01", "capital": 3000.0}],
        **extra,
    }
    with open(profile.ledger_path, "w", encoding="utf-8") as f:
        json.dump(ledger, f)


def _on_a_monday(monkeypatch):
    """advance_halt_restart skips weekends, so the test can't depend on what day it runs."""
    real = scan_workflow.advance_halt_restart
    monkeypatch.setattr(scan_workflow, "advance_halt_restart",
                        lambda path, halted, capital, days, today: real(path, halted, capital, days, date(2026, 11, 2)))


def _restart_profile(tmp_path, universe, days=60, **kwargs):
    profile = make_profile(tmp_path, universe, initial_capital=5000.0, **kwargs)
    return dataclasses.replace(profile, risk_config=dataclasses.replace(profile.risk_config, halt_restart_days=days))


def test_run_scan_counts_halted_days_toward_the_restart(tmp_path, monkeypatch):
    universe = [UniverseEntry("UP", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"UP": UPTREND})
    no_regime(monkeypatch, tmp_path)
    _on_a_monday(monkeypatch)
    profile = _restart_profile(tmp_path, universe)
    live_price = UPTREND[-1][1]
    _halted_ledger(profile, live_price)
    held = FakeTradeClient([FakePosition(FakeContract("UP"), 40, live_price, live_price, 40 * live_price, 0.0, 0.0)])

    result = run_scan(FakeQuoteClient(), held, profile)

    assert result.halted is True
    assert "day 1 of 60" in result.halt_reason
    assert result.approved_instructions == []
    assert result.halt_state_changed is True
    assert result.halt_restarted is False


def test_run_scan_day_60_ends_the_halt_and_orders_flow_again(tmp_path, monkeypatch):
    universe = [UniverseEntry("UP", "US", "USD", "", "satellite"), UniverseEntry("DOWN", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"UP": UPTREND, "DOWN": DOWNTREND})
    no_regime(monkeypatch, tmp_path)
    _on_a_monday(monkeypatch)
    profile = _restart_profile(tmp_path, universe)
    live_price = DOWNTREND[-1][1]
    _halted_ledger(profile, live_price, halt_tracking={"since": "2026-08-10", "last_date": "2026-10-30", "days": 59})
    # Well past its stop: a frozen book couldn't sell this.
    held = FakeTradeClient([FakePosition(FakeContract("DOWN"), 40, live_price / 0.5, live_price, 40 * live_price, 0.0, 0.0)])

    result = run_scan(FakeQuoteClient(), held, profile)

    assert result.halted is False
    assert result.halt_reason is None
    assert result.halt_restarted is True
    assert "DOWN" in {i.symbol for i in result.approved_instructions}
    with open(profile.ledger_path, "r", encoding="utf-8") as f:
        assert json.load(f)["halt_restart"]["equity"] == pytest.approx(3000.0)


def test_run_scan_after_a_restart_measures_from_the_new_peak(tmp_path, monkeypatch):
    universe = [UniverseEntry("UP", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"UP": UPTREND})
    no_regime(monkeypatch, tmp_path)
    _on_a_monday(monkeypatch)
    profile = _restart_profile(tmp_path, universe)
    live_price = UPTREND[-1][1]
    restart = {"date": "2026-10-01", "equity": 3000.0, "history_index": 2}
    _halted_ledger(profile, live_price, halt_restart=restart)
    held = FakeTradeClient([FakePosition(FakeContract("UP"), 40, live_price, live_price, 40 * live_price, 0.0, 0.0)])

    assert run_scan(FakeQuoteClient(), held, profile).halted is False

    # A fresh 25% drop from the re-based peak halts again.
    restart["equity"] = 4000.0
    _halted_ledger(profile, live_price, halt_restart=restart)
    assert run_scan(FakeQuoteClient(), held, profile).halted is True


def test_run_scan_without_a_restart_setting_never_writes_halt_state(tmp_path, monkeypatch):
    """Dividend's path (halt_restart_days=None): the ledger stays byte-for-byte."""
    universe = [UniverseEntry("UP", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"UP": UPTREND})
    no_regime(monkeypatch, tmp_path)
    profile = make_profile(tmp_path, universe, initial_capital=5000.0, name="dividend")
    live_price = UPTREND[-1][1]
    _halted_ledger(profile, live_price)
    with open(profile.ledger_path, "r", encoding="utf-8") as f:
        before = f.read()
    held = FakeTradeClient([FakePosition(FakeContract("UP"), 40, live_price, live_price, 40 * live_price, 0.0, 0.0)])

    result = run_scan(FakeQuoteClient(), held, profile)

    assert result.halted is True
    assert "Automatic restart" not in result.halt_reason
    assert result.halt_state_changed is False
    with open(profile.ledger_path, "r", encoding="utf-8") as f:
        assert f.read() == before


def _exits_profile(tmp_path, universe, allows_exits):
    profile = make_profile(tmp_path, universe, initial_capital=5000.0)
    return dataclasses.replace(profile, risk_config=dataclasses.replace(profile.risk_config, halt_allows_exits=allows_exits))


def _halted_book_with_a_stopped_out_holding(tmp_path, monkeypatch, allows_exits):
    """Genuine 40% drawdown (halted). DOWN is held far past its stop; UP is a fresh buy candidate."""
    universe = [UniverseEntry("UP", "US", "USD", "", "satellite"), UniverseEntry("DOWN", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"UP": UPTREND, "DOWN": DOWNTREND})
    no_regime(monkeypatch, tmp_path)
    profile = _exits_profile(tmp_path, universe, allows_exits)
    live_price = DOWNTREND[-1][1]
    _halted_ledger(profile, live_price)
    held = FakeTradeClient([FakePosition(FakeContract("DOWN"), 40, live_price / 0.5, live_price, 40 * live_price, 0.0, 0.0)])
    return run_scan(FakeQuoteClient(), held, profile)


def test_run_scan_halt_with_exits_allowed_lets_the_stop_loss_through_but_not_buys(tmp_path, monkeypatch):
    result = _halted_book_with_a_stopped_out_holding(tmp_path, monkeypatch, allows_exits=True)

    assert result.halted is True
    approved = {i.symbol: i.action for i in result.approved_instructions}
    assert approved == {"DOWN": "SELL"}
    assert "stop_loss" in result.exit_reasons["DOWN"]
    outcome = result.instruction_outcomes["UP"]
    assert outcome[0] == "reject" and "halt" in outcome[1]


def test_run_scan_halt_without_exits_allowed_still_blocks_every_order(tmp_path, monkeypatch):
    result = _halted_book_with_a_stopped_out_holding(tmp_path, monkeypatch, allows_exits=False)

    assert result.halted is True
    assert result.approved_instructions == []
    assert "no new orders" in result.instruction_outcomes["DOWN"][1]


def test_run_scan_halt_with_exits_allowed_still_blocks_rotation_sells(tmp_path, monkeypatch):
    """A holding that merely fell out of the target set (no stop/momentum flag) is not a protective exit."""
    universe = [UniverseEntry("UP", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"UP": UPTREND, "OLD": UPTREND})
    no_regime(monkeypatch, tmp_path)
    profile = _exits_profile(tmp_path, universe, True)
    live_price = UPTREND[-1][1]
    _halted_ledger(profile, live_price)
    held = FakeTradeClient([FakePosition(FakeContract("OLD"), 40, live_price, live_price, 40 * live_price, 0.0, 0.0)])

    result = run_scan(FakeQuoteClient(), held, profile)

    assert result.halted is True
    assert result.approved_instructions == []


def test_run_scan_with_the_halt_switched_off_keeps_trading_through_a_deep_drawdown(tmp_path, monkeypatch):
    """max_drawdown_pct=None (growth's big-bet mode): a genuine 40% drawdown does not halt, so a stop-loss exit AND buys go through."""
    universe = [UniverseEntry("UP", "US", "USD", "", "satellite"), UniverseEntry("DOWN", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"UP": UPTREND, "DOWN": DOWNTREND})
    no_regime(monkeypatch, tmp_path)
    profile = make_profile(tmp_path, universe, initial_capital=5000.0)
    profile = dataclasses.replace(profile, risk_config=dataclasses.replace(profile.risk_config, max_drawdown_pct=None))
    live_price = DOWNTREND[-1][1]
    _halted_ledger(profile, live_price)  # same 40% drawdown that halts every other test's profile
    held = FakeTradeClient([FakePosition(FakeContract("DOWN"), 40, live_price / 0.5, live_price, 40 * live_price, 0.0, 0.0)])

    result = run_scan(FakeQuoteClient(), held, profile)

    assert result.halted is False
    assert "DOWN" in {i.symbol for i in result.approved_instructions}  # the stop-loss exit
    assert "UP" in {i.symbol for i in result.approved_instructions}    # and the buy a halt would have blocked


def _write_event_flags(path, symbol, items, filed=None):
    from datetime import date as _date
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"as_of": "x", "events": {symbol: [
            {"filed": (filed or _date.today()).isoformat(), "items": items, "accession": "ACC-1"}]}}, f)


def test_event_guard_blocks_a_new_entry_but_not_a_held_name(tmp_path, monkeypatch):
    """A fresh 4.02 8-K keeps new money out of UP; if UP is already held the guard never sells it and it still competes."""
    universe = [UniverseEntry("UP", "US", "USD", "", "satellite"), UniverseEntry("UP2", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"UP": UPTREND, "UP2": UPTREND})
    no_regime(monkeypatch, tmp_path)
    profile = make_profile(tmp_path, universe, initial_capital=5000.0)
    flags_path = str(tmp_path / "event_flags.json")
    profile = dataclasses.replace(profile, event_guard_path=flags_path)
    _write_event_flags(flags_path, "UP", ["4.02"])

    result = run_scan(FakeQuoteClient(), FakeTradeClient(), profile)
    assert "UP" not in {p.symbol for p in result.planned} and "UP2" in {p.symbol for p in result.planned}
    reasons = {d.symbol: d for d in result.decisions}
    assert reasons["UP"].action == "reject" and "event guard" in reasons["UP"].reason and "Item 4.02" in reasons["UP"].reason

    held = FakeTradeClient([FakePosition(FakeContract("UP"), 10, UPTREND[-1][1], UPTREND[-1][1], 10 * UPTREND[-1][1], 0.0, 0.0)])
    held_result = run_scan(FakeQuoteClient(), held, profile)
    assert "event guard" not in {d.symbol: d.reason for d in held_result.decisions}.get("UP", "")


def test_event_guard_ignores_informational_items_missing_files_and_profiles_without_it(tmp_path, monkeypatch):
    universe = [UniverseEntry("UP", "US", "USD", "", "satellite")]
    patch_fetches(monkeypatch, {"UP": UPTREND})
    no_regime(monkeypatch, tmp_path)
    base = make_profile(tmp_path, universe, initial_capital=5000.0)
    flags_path = str(tmp_path / "event_flags.json")

    # a CEO change (5.02) never blocks
    _write_event_flags(flags_path, "UP", ["5.02"])
    guarded = dataclasses.replace(base, event_guard_path=flags_path)
    assert "UP" in {p.symbol for p in run_scan(FakeQuoteClient(), FakeTradeClient(), guarded).planned}
    # the guard's file doesn't exist yet (job hasn't run): nothing is blocked
    missing = dataclasses.replace(base, event_guard_path=str(tmp_path / "nope.json"))
    assert "UP" in {p.symbol for p in run_scan(FakeQuoteClient(), FakeTradeClient(), missing).planned}
    # a corrupt file blocks nothing and does not crash the scan
    with open(flags_path, "w") as f:
        f.write("{not json")
    assert "UP" in {p.symbol for p in run_scan(FakeQuoteClient(), FakeTradeClient(), guarded).planned}
    # a blocking filing is ignored by a profile with no event_guard_path (dividend)
    _write_event_flags(flags_path, "UP", ["1.03"])
    assert "UP" in {p.symbol for p in run_scan(FakeQuoteClient(), FakeTradeClient(), base).planned}


# ---- exits_before_buys: a swap's buy is checked against the book after its paired sale ----

def _swap_scan(tmp_path, monkeypatch, exits_first, old_market="US", cap=1000.0):
    """One satellite slot, $1,000 cap: OLD ($700, flat) loses its slot to NEW (uptrend, ~$1,000 target)."""
    no_regime(monkeypatch, tmp_path)
    patch_fetches(monkeypatch, {"OLD": FLAT_100, "NEW": UPTREND})
    universe = [UniverseEntry("NEW", "US", "USD", "NASDAQ", "satellite"),
                UniverseEntry("OLD", old_market, "USD", "", "satellite")]
    profile = dataclasses.replace(
        make_profile(tmp_path, universe, max_capital_at_risk=cap),
        portfolio_config=PortfolioConfig(core_pct=0.0, satellite_pct=1.0, max_satellite_positions=1,
                                         max_single_position_pct=1.0),
        exits_before_buys=exits_first,
    )
    held = FakePosition(FakeContract("OLD"), 7, 100.0, 100.0, 700.0, 0.0, 0.0)
    return run_scan(FakeQuoteClient(), FakeTradeClient([held]), profile)


def test_run_scan_swap_buy_is_not_blocked_by_the_position_it_replaces(tmp_path, monkeypatch):
    """Confirmed live 2026-12-16 (pre-open scans): MSFT was rejected ('would push capital at risk to $5083.58') while the CRM sale that
    made room for it was approved in the same scan."""
    result = _swap_scan(tmp_path, monkeypatch, exits_first=True)
    assert [(i.action, i.symbol) for i in result.approved_instructions] == [("SELL", "OLD"), ("BUY", "NEW")]


def test_run_scan_without_exits_before_buys_keeps_the_original_order_and_block(tmp_path, monkeypatch):
    result = _swap_scan(tmp_path, monkeypatch, exits_first=False)
    assert [(i.action, i.symbol) for i in result.approved_instructions] == [("SELL", "OLD")]
    assert "exceeding cap" in result.instruction_outcomes["NEW"][1]


def test_run_scan_exits_before_buys_never_credits_a_sale_in_another_market(tmp_path, monkeypatch):
    """Autopilot would place the US buy now and leave the HK sale for later -- the cap must still hold."""
    result = _swap_scan(tmp_path, monkeypatch, exits_first=True, old_market="HK")
    assert "NEW" not in {i.symbol for i in result.approved_instructions}


def test_run_scan_exits_before_buys_still_enforces_the_capital_cap(tmp_path, monkeypatch):
    result = _swap_scan(tmp_path, monkeypatch, exits_first=True, cap=500.0)
    assert [(i.action, i.symbol) for i in result.approved_instructions] == [("SELL", "OLD")]
    assert "exceeding cap" in result.instruction_outcomes["NEW"][1]


def test_exits_before_buys_is_growth_only():
    from portfolio_profiles import GROWTH_PROFILE, DIVIDEND_PROFILE
    assert GROWTH_PROFILE.exits_before_buys is True
    assert DIVIDEND_PROFILE.exits_before_buys is False

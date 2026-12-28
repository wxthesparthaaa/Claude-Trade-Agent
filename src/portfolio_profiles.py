"""
Bundles everything that used to be hardcoded to the one growth portfolio
into a PortfolioProfile, so the same scan/execute/dashboard pipeline can
run against either the existing $1,000 growth/momentum portfolio or a
new dividend/income portfolio -- both live in the SAME Tiger account,
tracked as separate internal ledgers (the user's explicit choice), not
separate brokerage accounts.

Hard constraint this creates, enforced by the assertion at the bottom of
this module: Tiger reports one combined position per symbol for the
whole account -- it has no concept of "these shares belong to the
dividend ledger, those to growth." A symbol can therefore only ever
belong to ONE profile's universe, or the two ledgers would silently
mis-attribute each other's fills. Keeping the universes disjoint is far
simpler than trying to solve cross-attribution, and there's no real need
for both portfolios to hold the same ticker.
"""
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from universe import UniverseEntry, DEFAULT_UNIVERSE, DIVIDEND_UNIVERSE
from portfolio_construction import PortfolioConfig
from risk_engine import RiskConfig
from exit_rules import ExitConfig
from core_switch import CoreSwitchConfig
from state_paths import (
    LEDGER_PATH, DECISION_LOG_PATH, SNAPSHOT_PATH, PENDING_APPROVALS_PATH,
    LEDGER_PATH_DIVIDEND, DECISION_LOG_PATH_DIVIDEND, SNAPSHOT_PATH_DIVIDEND, PENDING_APPROVALS_PATH_DIVIDEND,
    JOURNAL_PATH, JOURNAL_PATH_DIVIDEND, EVENT_FLAGS_PATH,
    CHANGELOG_PATH, CHANGELOG_PATH_DIVIDEND,
    SCAN_SETTINGS_PATH, SHORTLIST_PATH, SCAN_SETTINGS_PATH_DIVIDEND, SHORTLIST_PATH_DIVIDEND,
    PAUSED_SYMBOLS_PATH, PAUSED_SYMBOLS_PATH_DIVIDEND,
    EXTRA_UNIVERSE_PATH, EXTRA_UNIVERSE_PATH_DIVIDEND,
    SECTOR_SUGGESTIONS_PATH, SECTOR_SUGGESTIONS_PATH_DIVIDEND,
)
from universe_extra import load_extra_universe

DIVIDEND_PORTFOLIO_CAPITAL_ENV = "DIVIDEND_PORTFOLIO_CAPITAL"

# Yield-first scoring, vs. growth's momentum-first default (stock_signal's
# own built-in default: {"momentum": 0.6, "div_yield": 0.3, "news_tilt": 0.1}).
DIVIDEND_SCORING_WEIGHTS = {"momentum": 0.2, "div_yield": 0.7, "news_tilt": 0.1}


@dataclass
class PortfolioProfile:
    name: str                     # "growth" | "dividend" -- also the ?portfolio= query param value
    initial_capital: float
    universe: List[UniverseEntry]
    portfolio_config: PortfolioConfig
    risk_config: RiskConfig
    allow_short: bool
    active: bool
    ledger_path: str
    decision_log_path: str
    snapshot_path: str
    pending_approvals_path: str
    journal_path: str
    changelog_path: str
    scan_settings_path: str
    shortlist_path: str
    paused_symbols_path: str
    extra_universe_path: str
    sector_suggestions_path: str
    scoring_weights: Optional[Dict[str, float]] = None  # None -> stock_signal.score_symbol's own default
    confidence_scale: Optional[float] = None  # None -> the confidence/shortlist/autopilot system is off for this profile
    exit_config: Optional[ExitConfig] = None  # None -> scan_workflow.run_scan falls back to ExitConfig()'s own defaults
    rank_mode: str = "score"  # "score" ranks by composite score; "trend_quality" by stock_signal.trend_quality_score
    core_switch: Optional[CoreSwitchConfig] = None  # None -> core trend-ranked as before; see core_switch.py
    event_guard_path: Optional[str] = None  # event_flags.json: growth only; None -> no SEC 8-K event guard (event_guard.py)
    # Risk-check (and place) exits before buys, so a swap's buy is measured against the book AFTER its paired sale.
    # See scan_workflow._exits_before_buys. False keeps the original order (buys first).
    exits_before_buys: bool = False


def portfolio_label(profile) -> str:
    """Human-facing name used to head every Telegram message -- both
    portfolios share one Tiger account and one chat, so an unlabeled
    alert can't be told apart."""
    return f"{profile.name.capitalize()} Portfolio"


def _dividend_capital_from_env() -> float:
    raw = os.environ.get(DIVIDEND_PORTFOLIO_CAPITAL_ENV, "0")
    try:
        return float(raw)
    except ValueError:
        return 0.0


def _build_growth_profile() -> PortfolioProfile:
    return PortfolioProfile(
        name="growth",
        initial_capital=1000.0,
        universe=DEFAULT_UNIVERSE,
        # rebalance_band_pct=0.20: an already-held, still-top-ranked
        # position isn't re-trimmed/topped-up until it drifts more than
        # 20% from its dollar target -- see execution.reconcile_positions'
        # docstring for the real incident (commissions from re-targeting
        # to the exact dollar figure on every scan exceeded the entire
        # realized trading P&L). Dividend got the same band later, after
        # its own test -- see its PortfolioConfig below.
        # BIG-BET MODE (the user's decision, 2026-11-24: "as aggressive as
        # possible", cash is safely stored elsewhere, drawdown doesn't
        # matter): no index core, two satellites at 50% each, no momentum
        # exit. Harness 2020-03..2026-11, $5k, vs the previous live config:
        # static +707% vs +298%, full +4621% vs +1004%, with maximum
        # drawdown 54% / 58% vs 32% / 41%; the min over 4 start dates and
        # $4k/$5k/$6k was +117% / +1152% vs +44% / +269%
        # (research/exp_1124d.py, exp_1124d.txt). One-line rollback to the
        # index-core profile: core_pct=0.40, satellite_pct=0.60,
        # max_satellite_positions=3, max_single_position_pct=0.35 and drop
        # momentum_exit_threshold from exit_config (core_switch below is
        # kept, it is simply dormant while core_pct is 0).
        portfolio_config=PortfolioConfig(
            core_pct=0.0, satellite_pct=1.0, max_satellite_positions=2,
            max_single_position_pct=0.50, rebalance_band_pct=0.20,
        ),
        risk_config=RiskConfig(
            max_capital_at_risk=1000.0,
            # Raised from the 0.35 default: a 50% position is a normal
            # order here, and this check (a fraction of the capital cap)
            # would reject it. The position cap above is the real limit.
            max_risk_per_trade_pct=1.0,
            allowed_strategies=("core_hold", "satellite_momentum", "satellite_short"),
            # The user's decision, 2026-10-31. A frozen book can only leave
            # the halt if its holdings rise, and backtests stayed frozen for
            # years: at $4,000-$6,000 starts the full universe's worst run
            # went from +74% to +1095% with this, the static median from
            # +141% to +258%, with no worse median drawdown (exp_1031f.txt).
            halt_restart_days=60,  # dormant while max_drawdown_pct is None below; kept so re-enabling the halt restores it
            # The user's decision, 2026-11-21: a halt no longer blocks a
            # stop-loss / momentum exit (buys, rotation sells and trims stay
            # blocked). Backtests were MIXED -- static 273% vs 244% with
            # fewer halted days, but the semis-heavy full universe 866% vs
            # 1413% (a frozen book rode the V-shaped rebounds). One-line
            # revert: set this to False.
            halt_allows_exits=True,
            # THE HALT IS OFF (the user's decision, 2026-11-24, "remove the
            # halt too"): growth never stops trading on a drawdown, however
            # deep. Backtest on the big-bet config: full universe +12,969%
            # vs +4,621% with the 25% halt, but the static universe
            # +658% vs +707% and a worse worst-case start (+58% vs +117%)
            # -- the result swings with when the halt happens to trip, so
            # this is a bet, not an edge (exp_1124d / q2). One-line
            # revert: max_drawdown_pct=0.25.
            max_drawdown_pct=None,
        ),
        allow_short=True,
        active=True,
        ledger_path=LEDGER_PATH,
        decision_log_path=DECISION_LOG_PATH,
        snapshot_path=SNAPSHOT_PATH,
        pending_approvals_path=PENDING_APPROVALS_PATH,
        journal_path=JOURNAL_PATH,
        changelog_path=CHANGELOG_PATH,
        scan_settings_path=SCAN_SETTINGS_PATH,
        shortlist_path=SHORTLIST_PATH,
        paused_symbols_path=PAUSED_SYMBOLS_PATH,
        extra_universe_path=EXTRA_UNIVERSE_PATH,
        sector_suggestions_path=SECTOR_SUGGESTIONS_PATH,
        # Sigmoid scale for confidence.score_to_confidence: chosen so a
        # solid momentum candidate (score~0.15, ~20-25% momentum under
        # the 0.6/0.3/0.1 default weights) lands ~73% confidence, a
        # neutral score sits at exactly 50%, and a weak one (score~-0.15)
        # lands ~27% -- see src/confidence.py.
        confidence_scale=0.15,
        # stop_loss_pct=0.20 (vs ExitConfig's 0.15 default): backtested
        # against 3 years of real price history for growth's actually-
        # traded satellite names -- 20% showed both a better gross
        # return and notably fewer whipsaw exits (40 vs 54) than 15%,
        # which looks tuned tighter than these names' normal volatility.
        # momentum_exit_threshold stays at ExitConfig's default.
        # momentum_exit_threshold=-1.0 (momentum can't fall below -100%)
        # switches the momentum-reversal exit OFF (2026-11-24): with two
        # 50% positions it only cut winners on dips; the 20% stop stays.
        exit_config=ExitConfig(stop_loss_pct=0.20, momentum_exit_threshold=-1.0),
        # rank_mode="trend_quality": sleeves are ranked by the 126-day
        # log-price slope x R^2 instead of the composite score (which
        # still drives the confidence gate). Backtested 2020-03..2026-10
        # on the live universe, after commissions: +1530% vs +1084%, max
        # drawdown 40.5% vs 51.4%, ~60% fewer orders -- but drawdown is
        # worse on the static universe (36% vs 29%). Shipped 2026-10-24 by
        # the user's decision as a deliberate tradeoff; rollback trigger
        # in research/shipped_changes.md.
        rank_mode="trend_quality",
        # Index core (research routine, 2026-11-21, passed the auto-ship
        # bar; research/exp_1121*.py): the core sleeve holds QQQ while
        # QQQ is above its 200-day SMA (2% hysteresis band) and stays in
        # cash otherwise, instead of trend-ranking the core ETFs. QQQ is
        # exempt from the momentum-reversal exit (the stop still applies).
        # Satellites are unchanged. Harness 2020-03..2026-11 vs live:
        # +971% vs +712% (MDD 40.5 vs 41.4), static +281% vs +219% (MDD
        # 31.6 vs 35.8), jackknife 20/20. Rollback trigger in
        # research/shipped_changes.md; revert = core_switch=None.
        core_switch=CoreSwitchConfig(symbol="QQQ", sma_days=200, band_pct=0.02),
        # SEC 8-K event guard (2026-11-26): no NEW entry for 5 days after a bankruptcy / delisting /
        # debt-acceleration / non-reliance filing. Growth only; dividend untouched. Revert = delete this line.
        event_guard_path=EVENT_FLAGS_PATH,
        # 2026-12-28 ops fix: at 50% per name a swap briefly counted 150% of equity (both holdings + the new one), so
        # the capital cap rejected the buy while approving the sale (MSFT, both pre-open scans on 12/16; the 9:35 scan
        # only passed because a price drop cut the order from 4 shares to 3). Bites whenever equity > ~$3,333 at a $5,000 cap.
        exits_before_buys=True,
    )


def _build_dividend_profile() -> PortfolioProfile:
    capital = _dividend_capital_from_env()
    return PortfolioProfile(
        name="dividend",
        initial_capital=capital,
        universe=DIVIDEND_UNIVERSE,
        portfolio_config=PortfolioConfig(
            core_pct=1.0, satellite_pct=0.0,
            max_core_positions=8, max_satellite_positions=0,
            max_single_position_pct=0.15, min_position_pct=0.05,
            # rebalance_band_pct=0.20, applied 2026-10-28 after
            # research/dividend_band_test.py: holding the names fixed and
            # rebalancing equal-weight daily, no band = ~600 orders/yr
            # and ~5-6% of capital/yr in $2.98 fees (live: 78 orders and
            # $232 in 30 days, 69 of them under $300); a 20% band = 3-7
            # orders/yr and ~0.05% in fees, with equal-or-better return
            # and drawdown on all three holding sets tried. Tradeoff: a
            # held position may now drift to ~16.8% of capital (14% target
            # x 1.2), slightly past max_single_position_pct's 15% -- a
            # 0.10 band holds it to ~15.4% at almost the same fee saving.
            rebalance_band_pct=0.20,
        ),
        risk_config=RiskConfig(
            max_capital_at_risk=capital,
            allowed_strategies=("core_hold",),   # explicitly excludes satellite_momentum/satellite_short
        ),
        allow_short=False,
        active=capital > 0,
        ledger_path=LEDGER_PATH_DIVIDEND,
        decision_log_path=DECISION_LOG_PATH_DIVIDEND,
        snapshot_path=SNAPSHOT_PATH_DIVIDEND,
        pending_approvals_path=PENDING_APPROVALS_PATH_DIVIDEND,
        journal_path=JOURNAL_PATH_DIVIDEND,
        changelog_path=CHANGELOG_PATH_DIVIDEND,
        scan_settings_path=SCAN_SETTINGS_PATH_DIVIDEND,
        shortlist_path=SHORTLIST_PATH_DIVIDEND,
        paused_symbols_path=PAUSED_SYMBOLS_PATH_DIVIDEND,
        extra_universe_path=EXTRA_UNIVERSE_PATH_DIVIDEND,
        sector_suggestions_path=SECTOR_SUGGESTIONS_PATH_DIVIDEND,
        scoring_weights=DIVIDEND_SCORING_WEIGHTS,
        # Sigmoid scale for confidence.score_to_confidence, calibrated
        # against real decision_log_dividend.json history (23 scored
        # decisions, range ~0.0058-0.0838) -- dividend's yield-first
        # scoring produces much smaller score magnitudes than growth's
        # momentum-first one, so it needs its own, much smaller scale.
        # At 0.06, a strong yield pick (score~0.08, e.g. HDV/MO) lands
        # ~70%+ confidence while a weak one (score~0.01) sits near 50%,
        # a comparable spread to growth's own calibration.
        confidence_scale=0.06,
    )


GROWTH_PROFILE = _build_growth_profile()
DIVIDEND_PROFILE = _build_dividend_profile()

ALL_PROFILES = (GROWTH_PROFILE, DIVIDEND_PROFILE)
PROFILES_BY_NAME = {p.name: p for p in ALL_PROFILES}
ACTIVE_PROFILES = [p for p in ALL_PROFILES if p.active]


def assert_universes_disjoint(profiles=ALL_PROFILES) -> None:
    """
    Tiger reports one combined position per symbol for the whole account
    -- if two profiles' universes shared a symbol, their ledgers would
    mis-attribute each other's fills. Fails loudly at import time (and is
    directly unit tested) rather than silently corrupting state later.
    """
    seen = {}
    for profile in profiles:
        for entry in profile.universe:
            if entry.symbol in seen and seen[entry.symbol] != profile.name:
                raise AssertionError(
                    f"Symbol '{entry.symbol}' appears in both '{seen[entry.symbol]}' and "
                    f"'{profile.name}' portfolio universes -- universes must stay disjoint, "
                    "since Tiger reports one combined position per symbol for the account."
                )
            seen[entry.symbol] = profile.name


assert_universes_disjoint()


def get_profile(name: str) -> PortfolioProfile:
    if name not in PROFILES_BY_NAME:
        raise ValueError(f"Unknown portfolio profile '{name}' -- expected one of {list(PROFILES_BY_NAME)}")
    return PROFILES_BY_NAME[name]


def effective_universe(profile: PortfolioProfile) -> List[UniverseEntry]:
    """profile.universe (the static, code-defined list) plus any symbols
    a human has approved adding via app.py's POST /universe/add route
    (see universe_extra.py) -- computed fresh on every call (a single
    small JSON read) rather than baked into the profile at import time,
    so an approval takes effect on the very next scan/dashboard load, no
    process restart needed. profile.universe itself is left untouched --
    it's still the same list assert_universes_disjoint checked above."""
    extra = load_extra_universe(profile.extra_universe_path)
    return profile.universe + [
        UniverseEntry(symbol=e.symbol, market=e.market, currency=e.currency, exchange=e.exchange, sleeve=e.sleeve)
        for e in extra
    ]


def validate_new_universe_entry(symbol: str, target_profile: PortfolioProfile) -> None:
    """Raises ValueError if `symbol` already appears in EITHER profile's
    effective universe (static + already-approved extras) -- the runtime
    counterpart to assert_universes_disjoint, which only ever checked
    the static universe at import and has no way to see a runtime
    addition. Call this BEFORE persisting an approval (app.py's
    POST /universe/add), not just at display time, so two
    near-simultaneous approvals for the same symbol in different
    profiles can't both succeed."""
    for profile in ALL_PROFILES:
        for entry in effective_universe(profile):
            if entry.symbol == symbol:
                raise ValueError(
                    f"'{symbol}' is already in the '{profile.name}' portfolio's universe -- "
                    "a symbol can only belong to one portfolio (Tiger reports one combined "
                    "position per symbol for the whole account)."
                )

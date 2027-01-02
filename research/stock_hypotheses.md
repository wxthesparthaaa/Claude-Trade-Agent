# Stock strategy hypotheses — living log (Options Agent, growth portfolio)

Append new dated entries at the bottom. Keep verdicts honest: say "inconclusive" when it is.

## Baseline (measured 2026-10-01, before the changes below)

- 12 closed round-trips, win rate 58.3%, avg win +$23.56 vs avg loss -$58.26 (payoff 0.40).
- Total realized P&L -$126.39. Commissions paid on growth: **$146.08 over 49 orders (~90 days)**,
  ~$2.98 flat per order — fees alone exceeded the entire realized loss.
- Cause (decision log): every held position re-targeted to its exact dollar weight on every
  scan (3x/day); AEHR logged ~38 buy/sell decisions in 6 weeks, mostly 1–4 share
  "reduce/increase toward target" trims. Also stop-out → re-buy → stop-out whipsaws (AEHR 9/8
  then 9/14; ALAB).
- 15 of 16 auto-added satellite symbols were in "Semiconductors & Semiconductor Equipment".
- Account peak $5,135 → $3,619 on 2026-10-01 (29.5% drawdown). Drawdown circuit breaker
  (25%) is live: while it is active **nothing trades**, so check it before judging a week.

## Active hypotheses (shipped 2026-10-01/02 — measure them weekly)

| # | Change | Prediction to check each week |
|---|---|---|
| H1 | `rebalance_band_pct=0.20` for growth (no trim/top-up within ±20% of target) | Orders/week and commissions/week fall sharply vs baseline; winners are no longer trimmed while still top-ranked |
| H2 | Stop-loss 15% → 20% for growth | Fewer stop-outs; fewer stop-out→re-entry pairs within 10 days |
| H3 | Max 3 auto-added symbols per sector | New auto-adds are diversified; satellite picks no longer all semis |

## Backtest evidence so far (3 yrs of daily bars, 18 symbols — single window, in-sample, treat as hints)

- Rebalance every N trading days, gross total return: 3d 117%, 5d 146%, 10d 133%, 21d 6.5%, 42d 66%,
  63d 88%. Net of $2.98/order: 3d 101%, 5d 133%, 10d 122%, 21d -1.5%, 42d 62%, 63d 84%.
  No clean "faster = worse" pattern; the module default (21d) was the worst.
- Stop-loss (rebalance 5d, cooldown 10d): 8% 157%, 10% 109%, 15% 166%, **20% 190%**, 25% 129%, 30% 143%;
  exits at 20%: 40 vs 54 at 15%.
- Stop-out cooldown: helped at 5d rebalance (10d cooldown 166% vs 146%), hurt at 3d. Inconclusive.

## Open hypotheses (not yet tested properly)

- H4: cooldown after a stop-out (inconclusive above).
- H5: true diversification — cap by theme/correlation, not just GICS label; prune existing semi pool.
- H6: momentum lookback/skip window tuning (currently 126/21).
- H7: regime/breadth gating of new entries (regime.json breadth + COT already exist).
- H8: fewer, higher-conviction satellite positions vs 3.
- H9: commission-aware minimum order size (skip orders whose notional is small vs the ~$3 fee).
- H10: volatility-scaled (ATR) stop instead of a fixed % stop.
- H11: confidence threshold (execute ≥70%) vs realized outcome — is confidence predictive at all?

## Log

### 2026-10-02 (Fri, week of 9/28–10/2) — first routine run

**State pull.** `pull_state_from_github()` returned `config/decision_log.json` empty (Contents API >1MB drop;
`src/github_state_sync.py` does NOT handle this). Fetched it via raw.githubusercontent.com (1,054,339 bytes).

**Week review — growth placed ZERO orders this week.** Tiger `get_filled_orders` 9/28–10/2: 12 fills, all
dividend symbols (ABBV/JEPI/MO/KO/SPYD). Last growth fill: 2026-09-21. So no closed trades, win rate/payoff
n/a, $0 commissions, no stop-outs or re-entries. For context, 9/14–9/21 (6 sessions): 27 growth orders
≈ $80 commission (pre-H1).
Live growth positions (Tiger, 10/2): AEHR 6, ALAB 1, MRVL 2, XLK 2, IWM 1. Market value ≈ $2,250, unrealized
≈ +$277. Satellite = 100% semis (AEHR/ALAB/MRVL).

**Operational faults found (NOT strategy; outside research scope — src/ not touched, flagged to the user):**
1. `config/decision_log.json` passed 1 MiB on 9/21 (its last GitHub commit is 9/21 21:35 SGT). From then on,
   `pull_state_from_github` writes it as a 0-byte file and `decision_log.write_decision_log` would `json.load`
   an empty file. That is consistent with every growth scan since 9/22 failing: no growth decisions, no growth
   fills, while dividend (383 KB log) kept trading daily. Strongly suspected, not confirmed from Render logs.
2. `reporting.py` daily mark-to-market calls `refresh_snapshot(..., profile.universe, ...)`, the STATIC
   universe. It therefore omits the auto-added satellites (AEHR/ALAB/MRVL ≈ $1,560). The ledger reads $3,627,
   but cash $2,948 + live positions ≈ $5,195, which is above the $5,135 peak. The "29.5% drawdown" in the
   baseline above is an artifact. `scan_workflow` also sizes targets off `latest_capital(ledger)`, i.e. off
   the understated figure.
   → Drawdown halt: the scan itself appends live capital (≈$5.2k) to the curve, so it would NOT be halted.
   But the scan isn't running (item 1).

**Hypotheses vs this week:** H1, H2, H3 — **no evidence** (no growth scans or orders ran). H3: no new
auto-adds since 9/06; the existing satellite pool is still semis-only.

**Harness built (closes all three "Known harness gaps"):** `research/harness.py`
- $2.98/order, daily scan-at-open with fills at the open, integer shares
- live reconcile + band rule, confidence gate on new entries only
- 20% stop from average cost, momentum-reversal exit
- optional 25% halt that blocks ALL orders (as live)

Bars come from `research/fetch_bars.py`: Tiger, 2019-08 → 2026-10, 41 US symbols, cached and gitignored.
Universes:
- "static" = code universe, US only. Less biased; this is the primary universe.
- "full" = static + extra_universe semis. Hindsight-picked, so biased.

Simplifications: no dividends, news, sector or regime tilts, shorts, or HK/SG names.
Rolling windows: W1 20/03–21/09, W2 21/09–23/03, W3 23/03–24/09, W4 24/09–26/10.
Scripts: `experiments.py` (sweeps), `robust.py` (escalation-bar check), `walkforward.py`.

**Results (live config, 2020-03→2026-10, $5k):**

| Config | Static universe | Full universe |
|---|---|---|
| Live (band 0.2, stop 0.2) | +305%, MDD 28.9%, 815 orders, $2.4k commissions | +1318%, MDD 51% |
| Old (band 0, stop 0.15) | +23%, MDD 30.6%, 1,094 orders | +510% |

The old config's +23% includes 1,002 days frozen by the halt.

- **H1 band** — supported. Band 0: +118% vs +310% (halt off), $6.6k vs $2.5k commissions. Bands
  0.1–0.6 are all similar to each other.
- **H2 20% stop** — supported vs 10–15%. 15%: +275%, W4 +22% vs +29%. 25–30% and no stop are about equal
  to 20%. The stop rarely binds (14 stop-outs in 6.5 yrs).
- **H4 cooldown** — inconclusive. Static: 5/10/20d ≤ base. Full: 5d/20d helped. Mixed, drop priority.
- **H6 momentum windows** — 126/21 is fine. 189/21 and 252/21 are much worse in 2022 on static. 126/5 has
  higher return but a higher MDD. No change.
- **H7 SPY>200d entry gate** — no help: static +296% vs +310%, full +520% vs +701%.
- **H8 satellite count** — 3 is best on static. 2 wins on full, but that is semis-hindsight. No change.
- **H9 min order size** — irrelevant once the band exists: $100/$200 change nothing, $400 is noise.
- **H10 ATR/trailing stops** — trailing 15–25% hurts (more whipsaw). ATR×4 slightly better on static
  (+367%), ATR×2–3 worse. Not robust.
- **H11 confidence** — conf 80 alone: +386% vs +310% static, half the orders, 3/4 windows on both
  universes. **But knife-edge:** a ±20% score nudge (conf 75 / 84) fails, and with the halt on it wins only
  2–3 of 12 staggered starts.
- **Cadence** — weekly scan with weekly exits (cad5x): +358% static, +1,020% full (halt off). Fails the
  drawdown leg on static: W2 MDD +5.5 pts, and cad4x/cad6x +6–7 pts.
- **Momentum-reversal exit off** — +468% static, but W2 −18% vs −12.5% and MDD +4.8 pts. That is a 2022
  bear-market tradeoff, not a free lunch.

**Best candidate: band 0.5 + conf 80.**
- Halt off: passes on both universes — 3–4/4 windows, MDD better, 12/12 staggered starts, band 0.4/0.6
  nudges pass.
- Halt on, full universe: only 5/12 staggered starts.
- Conf nudge fails: conf 75 + band 0.5 wins 2/4 windows.
- Walk-forward (tune 2020–23, test 2023–26, band×conf grid): the in-sample pick beat LIVE out-of-sample in
  all 4 settings (static/full × halt on/off), e.g. static/halt: +157% vs +129%, MDD 25.9% vs 29.7%.
  With the halt off on static, LIVE ranked 20/20 out-of-sample.

**Verdict:** wider band (0.4–0.6) is the most consistent improvement found. It is robust on the static
universe but mixed on the semis-heavy full universe. The conf 80 gain is not robust to nudges.
**Nothing meets the escalation bar → no Telegram.**

**New hypotheses:**
- H12: the 25% halt blocks exits too, so a halted portfolio is frozen and path-dependent. Variants swung by
  up to −250 pts per window purely from halt timing. Consider letting stop/exit orders through a halt.
  Needs the user's design call.
- H13: decision-log growth >1 MiB silently breaks state sync (ops, see above).

**Next step:**
- Re-test band 0.5 alone on the full universe with more start offsets and halt-on.
- Add a dividend-yield term and sector tilt to the harness.
- Re-measure H1/H2 live once growth scans actually run again.

### 2026-10-10 (Sat, week of 10/5–10/9) — second routine run

**State pull.** Same as last week: `pull_state_from_github()` wrote `config/decision_log.json` as 0 bytes, so
I fetched it via raw.githubusercontent.com (1,054,339 bytes). It is **unchanged since 2026-09-21**. The last
GitHub commits of `decision_log.json` and `trade_journal.json` are both 9/21. Only `strategy_ledger.json`
updates; that is the daily 18:00 SGT mark-to-market.

**Week review — growth placed ZERO orders for the 3rd straight week.** Tiger fills 10/5–10/9:
- 13 fills, all dividend symbols (MO, ABBV, SPYD, VZ, JEPI, KO). Out of scope here.
- Growth: no closed trades, win rate and payoff n/a, $0 commissions, no stop-outs, no re-entries.

Live growth positions (Tiger, 10/10):

| Symbol | Shares | Avg cost | Price |
|---|---|---|---|
| AEHR | 6 | 88.94 | 84.71 (−4.8%) |
| ALAB | 1 | 296.81 | 339.81 |
| MRVL | 2 | 234.72 | 274.71 |
| XLK | 2 | 191.24 | 198.80 |
| IWM | 1 | 287.06 | 278.81 |

- Market value ≈ $2,074. Unrealized P&L ≈ +$104, down from ≈ +$277 on 10/2.
- Satellite is still 100% semis.
- These positions are **unmanaged**: no stop, momentum-exit, or rebalance check has run on them since
  9/21.
- Ledger capital is $3,626 (understated, see the 10/02 item 2), which reads as ~29% below the $5,135 peak.
  Whether the halt would be "active" is moot while the scan isn't running.

The operational faults from 10/02 (H13 decision-log >1 MiB; static-universe mark-to-market) look
unresolved. **This is the most important finding for the user**, and it is still outside research scope
(src/ not touched).

**Hypotheses vs this week:**
- H1, H2, H3: **no evidence**. No growth scans ran.
- H3: no new auto-adds.

**Harness changes** (`research/harness.py`, all off by default; LIVE results unchanged):
- `halt_mode='exits_ok'`: a halt blocks buys only.
- `halt_reset=N`: re-base the peak after N halted days.
- `group_cap`: max satellites per GICS industry group, from `config/sector_tags.json`.
- `corr_cap`: skip a satellite whose 63d return correlation with an already-picked one is above the cap.
- `score_mode='mom_vol'`: rank by momentum ÷ 63d volatility.

New robustness test: **universe jackknife**, i.e. 20 random universes that keep 70% of the satellites.
It checks that a win doesn't depend on which symbols happen to be in the universe.

Bars refreshed through 2026-10-09. Script: `research/exp_1010.py`. Outputs: `research/data/exp_1010_*.txt`.
Each test reports:
- the 4 rolling windows vs LIVE;
- staggered starts (12, or 24 every 2 months for band);
- the jackknife;
- halt on and off.

LIVE, 2020-03 → 2026-10-09:

| Universe | Halt on | Halt off |
|---|---|---|
| Static | +300%, MDD 28.9% | +305% |
| Full | +1275%, MDD 51.4% | +677% |

**Results (candidate vs LIVE):**

| Candidate | Universe / halt | Windows | Staggered starts | Jackknife | Full-period return vs LIVE (MDD) |
|---|---|---|---|---|---|
| band 0.4 | static / on | 3/4 | 14/24 | 13/20 | 349% vs 300% |
| **band 0.5** | static / on | 3/4 | **22/24** | **15/20** | 405% vs 300% (MDD 26.4 vs 28.9) |
| band 0.6 | static / on | 4/4 | 15/24 | 11/20 | 375% vs 300% |
| band 0.4 / 0.5 / 0.6 | static / off | 3/4, 3/4, 4/4 | 23/24, 24/24, 23/24 | 15/20, 16/20, 17/20 | 355%, 390%, 392% vs 305% |
| band 0.4 | full / on | 1/4 | 8/24 | 10/20 | 191% vs 1275% (halt froze it) |
| band 0.5 | full / on | **2/4** | 14/24 | 11/20 | 1247% vs 1275% |
| band 0.6 | full / on | 4/4 | 19/24 | 13/20 | 1664% vs 1275% |
| band 0.5 | full / off | 3/4 | 14/24 | 11/20 | 684% vs 677% |
| grpcap1 (1 semi max) | full / off | 3/4 | 12/12 | 5/20 | 958% vs 677%, MDD 38.3 vs 45.8 |
| grpcap1 | full / on | 3/4 | 2/12 | 6/20 | |
| grpcap1 | static / on | 1/4 | | 3/20 | |
| grpcap2 | full / off | 3/4 | 12/12 | 10/20 | |
| grpcap2 | static | 2–3/4 | | 3/20 | |
| corr 0.6–0.9 | all | 0–3/4 | 0–10/12 | 2–12/20 | **worse** |
| mom_vol (± band 0.5) | all | 0–2/4 | 0–1/12 | 1–11/20 | **clearly worse** (static +184% vs +300%) |
| exits_ok (halt) | all | 0/4 | 0/12 | | **far worse**: once it is in cash below the peak it never re-arms (static +194%, full +70%) |
| exits_ok + reset60 | all | 0/4 | 1–4/12 | | worse |
| all + reset60 | all | 0/4 | 1–2/12 | | worse |
| all + reset20 | all | 0–1/4 | 1–6/12 | | worse |

**Verdict:**
- **H1 (band):** the wider-band result replicates on refreshed data with 2× the starts and the new jackknife.
  On the static universe, band 0.4–0.6 beats LIVE in every halt mode: 3–4/4 windows, 22–24/24 starts,
  13–17/20 jackknife, and MDD never worse by more than 1.6 points. On the semis-heavy full universe (what
  live actually trades) it is still mixed: band 0.5 with the halt on wins 2/4 windows, and nudges 0.4 vs 0.6
  swing from −1085 to +389 points. That swing is halt path-dependence, not the band itself. The per-window
  gains are also small (+1.5–2.3 points in W2/W3, −0.3 in W4); most of the edge is W1 compounding. So it
  does **not** meet "≥3/4 windows on the live setup". No escalation.
- **H5 diversification:** a GICS group cap of 1 sharply cuts drawdown on the full universe (MDD −8 to −10
  points per window with the halt off). But it fails the jackknife (5/20) and the static universe (1/4). A
  correlation cap is worse at every threshold. Reject a correlation cap. A group cap is a risk-control
  choice, not a return improvement, so it stays open as a design question for the user.
- **H12 halt redesign:** "let exits through" is worse unless the halt can re-arm. With no re-arm, a stopped-out
  portfolio sits in cash forever, because cash can't recover to the peak. Every variant tried lost to LIVE.
  If the user ever redesigns the halt, it needs a re-arm rule. None of the ones tried (20/60-day re-base)
  helped. Drop H12 as a return lever.
- **H14 (new: vol-adjusted momentum ranking):** rejected, worse everywhere.
- **Nothing meets the escalation bar → no Telegram.**

**Next step:**
- Re-measure H1–H3 live once growth scans resume. The ops fault (H13) is blocking all live evidence.
- If band is revisited: rerun the walk-forward with the jackknife on the full universe with the halt on.
  Also try a halt that measures drawdown on a trailing 1-year peak instead of the all-time peak. The halt
  path-dependence is what makes every full-universe verdict noisy.

### 2026-10-17 (Sat, week of 10/12–10/16) — third routine run

**State pull.** Same as before:
- `pull_state_from_github()` wrote `config/decision_log.json` as 0 bytes.
- I re-fetched it via raw.githubusercontent.com (1,054,339 bytes). It still ends on **2026-09-21**.
- `trade_journal.json` was last committed 9/21. `strategy_ledger.json` only gets the daily mark-to-market
  (10/16: $3,602, still the understated static-universe figure).

**Week review — growth placed ZERO orders for the 4th straight week.**
- Tiger fills 10/12–10/16: 24 fills, all dividend symbols, out of scope.
- Growth: no closed trades, win rate and payoff n/a, $0 commissions, no stop-outs, no re-entries.
- The growth positions are still unmanaged, and this was a bad week to be unmanaged:

| Symbol | Shares | Avg cost | Close 10/9 | Close 10/16 | Week | vs cost |
|---|---|---|---|---|---|---|
| AEHR | 6 | 88.94 | 84.64 | 60.60 | −28.4% | **−31.9%** |
| ALAB | 1 | 296.81 | 342.21 | 285.82 | −16.5% | −3.7% |
| MRVL | 2 | 234.72 | 275.28 | 227.83 | −17.2% | −2.9% |
| XLK | 2 | 191.24 | 198.78 | 183.47 | −7.7% | −4.1% |
| IWM | 1 | 287.06 | 278.94 | 270.44 | −3.0% | −5.8% |

- Growth market value fell from $2,077 to $1,742, a drop of **$335 (−16%) in one week**. Unrealized P&L
  went from +$104 to **−$227**.
- Satellite concentration is still 100% semis. The three satellites fell 16–28% together.
- **AEHR breached the live 20% stop.** Stop level = 0.8 × 88.94 = 71.15, and the 10/15 open was 67.19. No
  scan ran, so nothing sold it. Selling 6 at 67.19 would have avoided a further ~$40 to the 10/16 close.
- Counterfactual from the harness: a fresh LIVE-config run (full universe, from 2026-03) would have rotated
  AEHR out on 9/30 and MRVL on 9/25 ("no longer a target"). That run was −10.0% this week, vs −16% on the
  stale book (static universe: −2.4%). So the ~4-week scan outage (H13) is now costing real money. Ranking
  rotation alone would have exited most of the semis before the drop.
- Drawdown halt: moot, since no scan runs.

**Hypotheses vs this week:**
- **H1, H2: no evidence**, because no orders ran.
- **H2 caveat:** this week shows a stop is only as good as the scans that check it. AEHR is 12 points past the
  stop.
- **H3: no new auto-adds.** But the week shows the cost of the old semis-only pool. All three satellites moved
  as one. That is anecdotal support for H5 (diversification as a risk control), not a return result.

**Tests run** (harness extended, all new parameters off by default, so LIVE results are unchanged):
- `halt_peak_window`
- `sma_exit`
- `crash_exit`
- `peak_exit`

Scripts are `research/exp_1017.py` and `research/wf_jack_1017.py`. Outputs are
`research/data/exp_1017_{halt,nohalt}.txt` and `research/data/wf_jack_1017.txt`. Bars were refreshed through
2026-10-16.

Each candidate vs LIVE gets the 4 windows, 12 staggered starts, and a 20-universe jackknife, on the static
and full universes, with the halt on and off.

LIVE, 2020-03 → 2026-10-16:

| Universe | Halt on | Halt off |
|---|---|---|
| Static | +286%, MDD 28.9% | +291% |
| Full | +1118%, MDD 51.4% | +590% |

| Candidate (motivation) | Result |
|---|---|
| H15 halt on a rolling 126/252/504-day peak | Static: 0/4 windows, 3–8/12 starts. Full: 2/4 windows, 2/12 starts. It lowers full-universe MDD (42 vs 51) but lowers return. **Reject.** |
| H16a SMA-cross exit, 50/100d (± 10d cooldown) | Every variant loses: 0–1/4 windows, 0–1/12 starts, up to 3× the orders. **Reject.** |
| H16a SMA200 exit | Full / halt off: 3/4 windows, 11/12 starts, 14/20 jackknife. But full / halt on: 0/4, 2/12, −250 points in W4. Static / halt on: 1/4. It only "wins" when the halt is off. **Reject.** |
| H16b crash exit (5/10/21-day drop of 15–25%, 10d cooldown) | 0–2/4 windows, 0–1/12 starts, 0–10/20 jackknife. Some cut full-universe MDD in W1–W3 by 5–24 points, but every one loses W4 by 54–226 points. **Reject.** |
| H16c exit at 20/25/30% below the 63-day high (± cooldown) | 0–1/4 windows, 0–1/12 starts, mostly worse MDD too. **Reject.** |
| H1 band walk-forward × jackknife (tune 2020–23, test 2023–26, per universe) | The in-sample band pick beat LIVE out-of-sample in **14/20** universes on full / halt on (median +19.4 points), 11/20 on static / halt on (+2.1), 12/20 on full / halt off (+10.3), and 14/20 on static / halt off (+6.2). MDD was no worse by >5 points in 80/80 cases. The picks cluster at 0.4–0.6 (0.2 was picked in only 8/80 cases). |

**Verdict:**
- **Faster exits (H16): firmly rejected.** In this momentum system, semis that drop sharply often recover
  while still top-ranked. Every faster exit sells those dips, then re-buys or misses the rebound. The
  existing 126/21 momentum-reversal exit plus the 20% stop is already the best exit set tested. This week's
  loss came from **no scans running**, not from a flaw in the exit rules.
- **H15 rolling-peak halt: rejected.**
- **H1 wider band:** the out-of-sample evidence keeps getting stronger. Walk-forward × jackknife is positive
  in all 4 settings, with no drawdown cost. But the escalation bar's rolling-window leg still fails on the
  live-like setup (full / halt on: band 0.5 wins only 2/4 windows, see 10/10). The jackknife is also only
  14/20, not overwhelming. Per the bar, **still no escalation**. It remains the leading candidate.
- **Nothing meets the escalation bar → no Telegram.**

**Next step:**
1. The ops fault (scan outage since 9/22, H13) dominates everything. The live book has no stop enforcement,
   and AEHR is already past its stop. The user needs to fix it. That is outside research scope; src/ was not
   touched.
2. Once scans resume, re-measure H1–H3 live.
3. Band: one more test, a 4-window check with the per-window best band chosen walk-forward (rolling re-tune),
   to see if the windows leg can pass.

### 2026-10-24 (Sat, week of 10/19–10/23) — fourth routine run

**State pull.** Same as before:
- `pull_state_from_github()` wrote `config/decision_log.json` as 0 bytes. `src/github_state_sync.py` still has no
  fallback for this.
- I re-fetched it via raw.githubusercontent.com (1,054,339 bytes). It still ends on **2026-09-21**.
- The last GitHub commit of `trade_journal.json` and `decision_log.json` is still 9/21 21:35 SGT.
  `strategy_ledger.json` only gets the daily mark-to-market (10/23: $3,588, the understated static-universe figure).

**Week review — growth placed ZERO orders for the 5th straight week.**
- Tiger fills 10/19–10/23: 25 fills, all dividend symbols (VZ, JEPI, MO, ABBV, SPYD, KO), out of scope.
- Growth: no closed trades, win rate and payoff n/a, $0 commissions, 0 orders, no stop-outs, no re-entries.
- Sector concentration: unchanged, the satellites are 100% semis. No new auto-adds.
- Drawdown halt: moot, since no scan runs.

| Symbol | Shares | Avg cost | Close 10/16 | Close 10/23 | Week | vs cost |
|---|---|---|---|---|---|---|
| AEHR | 6 | 88.94 | 60.60 | 55.31 | −8.7% | **−37.8%** |
| ALAB | 1 | 296.81 | 285.82 | 257.16 | −10.0% | −13.4% |
| MRVL | 2 | 234.72 | 227.83 | 228.51 | +0.3% | −2.6% |
| XLK | 2 | 191.24 | 183.47 | 183.23 | −0.1% | −4.2% |
| IWM | 1 | 287.06 | 270.44 | 275.75 | +2.0% | −3.9% |

- Growth market value went from $1,742 to $1,688 (**−3.1%**). Tiger shows unrealized P&L of **−$283**, against
  −$227 last week. SPY was −0.4% for the week and QQQ −0.8%.
- AEHR is now 18 points past its 20% stop (stop 71.15). It is still unmanaged.
- Counterfactual: a fresh LIVE-config harness run from 2026-03 returned −2.9% this week on the full universe and
  +0.6% on static. So the outage cost little *this* week. Over the two weeks it still costs ~−19% vs ~−13%
  on the full universe.
- The same counterfactual run made **1–2 day `not_target` round trips** in October: ALAB 10/19→10/20,
  ARM 10/20→10/21, INTC 10/21→10/23. That is pure churn at the top of the ranking among near-identical semis,
  and it motivates H18 below.

**Hypotheses vs this week:**
- **H1, H2, H3: no evidence**, because no orders ran.
- H2 again: a stop only works if a scan checks it.

**Harness changes** (`research/harness.py`). All are off by default, and LIVE results are unchanged (static
+288.2%, full +1084.0% to 10/24):
- `band_sched`: a time-varying band, for walk-forward re-tuning.
- `sat_weight_scheme='invvol'`.
- `min_hold`.
- `research/fetch_bars.py` now fetches 4 pages, because 3 pages × 600 bars had started at 2019-08-27. That
  was barely enough lookback for W1, and it would have eaten into W1 from next week.

Script: `research/exp_1024.py`. Outputs: `research/data/exp_1024_{wf,halt,nohalt,hold_halt,hold_nohalt}.txt`.
- W4 is extended to 10/24 in this run. Earlier `compare` runs silently ended W4 at 10/03, because of a
  default-argument binding.
- Everything else is the usual: 4 windows, 12 staggered starts, 20-universe jackknife, static/full × halt on/off.

LIVE, 2020-03 → 2026-10-24:

| Universe | Halt on | Halt off |
|---|---|---|
| Static | +288%, MDD 28.9%, 825 orders | +293% |
| Full | +1084%, MDD 51.4%, 981 orders | +570% |

| Candidate | Result |
|---|---|
| **H1 band, rolling walk-forward re-tune** (every 6 months from 2021-09, pick the best band on the expanding history so far by CAGR/MDD, then trade it; scored on W2–W4) | The picks are stable: 0.5 on static, 0.6 on full / halt on, 0.4–0.6 on full / halt off. W2–W4 wins: static / halt on 2/3; full / halt on 3/3 (MDD +2.7 in W4); static / halt off 3/3; full / halt off 1/3 (123% vs 168%). **Jackknife: it beats LIVE over 2021-09→now in only 8–10/20 universes, with median dRet −4.5 to +5.1 pts.** MDD is within 5 points in 18–20/20. |
| H18 rank-hold buffer 1 / 2 | Halves orders (825 → 384). Full / halt off: buf1 4/4 windows, 12/12 starts, 16/20 jackknife. But static / halt on: 2/4 windows, 2/12 starts, W4 MDD **+12.3**. Static / halt off: 1/4. buf2 is worse on static (static / halt on +11%). |
| buf1 + band 0.5 | Full / halt off: **4/4, 12/12, 19/20**, MDD within 1 point. Full / halt on: 3/4, 12/12, 14/20, W4 MDD +5.1. **Static / halt on: 1/4, W4 MDD +15.2.** Static / halt off: 2/4. |
| H21 minimum holding period 5/8/10/12/21 days before a `not_target` sell | Not monotone. Neighbouring values flip (static / halt on: hold8 2/4, hold10 3/4, hold12 2/4; jackknife 5–10/20). Fails the ±20% nudge. **Reject.** |
| H19 inverse-vol satellite sizing (± band 0.5) | 0–1/4 windows, 0–4/12 starts, 0–9/20 jackknife. **Reject.** |
| H20 core/satellite split 30/70, 50/50, 60/40 | It is a risk dial, not an edge. 30/70 wins on return (static / halt off 4/4, 12/12, 20/20) but MDD rises in every window, by **+7.1 to +9.1 in W4**, so it fails the drawdown leg. 50/50 and 60/40 cut MDD by up to 20 points but lose return in nearly every window. No change, unless the user wants less risk. |

**Verdict:**
- **H1 wider band: weakened.** The anchored walk-forward (10/17) was positive. With the band re-tuned every
  6 months and scored from 2021-09 on, it is a coin flip across the jackknife (8–10/20), even though the
  picks consistently land on 0.4–0.6. Most of the band's historical edge comes from W1 (2020–21) compounding.
  It is no longer a strong candidate. It is probably harmless, but it is not "significantly better".
- **H18 rank buffer:** the right mechanism for the churn seen this month. Holding a still-near-top semi
  instead of swapping it for a near-identical one saves ~half the orders. It works on the semis-heavy full
  universe and fails on static, with a large W4 drawdown cost there. That is consistent with it only paying
  where the satellite pool is full of near-substitutes. It is universe-dependent, so not robust.
- H19, H20, H21: rejected or no change.
- **Nothing meets the escalation bar → no Telegram.**

**Next step:**
1. The ops fault (scan outage since 9/22, H13) is now 5 weeks old. The live book is unmanaged, AEHR is −38%
   vs cost and 18 points past its stop, and the growth sleeve has lost ~$510 of unrealized P&L since 10/2. This
   is outside research scope (src/ not touched), but it is the thing that matters for the user.
2. When scans resume, re-measure H1–H3 live.
3. If H18 is pursued, test a buffer that applies only within one GICS group (swap between same-group
   substitutes only). That targets the churn mechanism without holding losers on the static universe.

### 2026-10-24 (later) — the user reset the routine; scan outage fixed

- The user rejected the four research-only runs: nothing reached the live system, while the dividend portfolio
  outperformed.
- The routine is reworked (`research/README.md`):
  - health check first;
  - benchmark against dividend, SPY and QQQ;
  - minimum idea volume (≥8 new, ≥6 tested per run) with `research/idea_backlog.md`;
  - an **auto-ship bar with guardrails**, authorised by the user;
  - one Telegram every week.
- **H13 fixed and shipped (0c207a3a):**
  - The >1 MB decision log was synced as 0 bytes, and every growth scan crashed on `json.load` from 9/22.
  - The pull now fetches large files raw. The log is crash-proof and capped at 60 days.
  - The daily mark-to-market now includes auto-added satellites. It was omitting ~$1,044 of growth positions.
  - The full suite passes (723). Tracked in `research/shipped_changes.md`.

### 2026-10-24 run 2 — first run of the reworked routine (run on request)

**Health.**
- Growth has not traded since 9/22. The cause is fixed (0c207a3a, deployed today); the first scan is Monday
  10/26.
- Halt not active: real equity ≈ $4,634 (cash $2,948 + positions $1,686) vs the $5,135 peak, −9.8%.
- Tests pass (723). State sync now pulls the full 1.09 MB decision log.

**Benchmark.** Growth's real equity on 9/21 was $4,996.

| | Week 10/19–23 | Since 9/21 | Since start |
|---|---|---|---|
| Growth (real equity) | −1.2% (−$54) | −7.2% | −7.3% (from $5,000 on 8/12) |
| Dividend | +0.7% | +3.4% | +4.2% (from $30,000 on 8/15) |
| SPY | −0.4% | −1.8% | −2.1% |
| QQQ | −0.8% | −5.0% | −3.7% |

Why dividend is ahead: low-beta defensive holdings (MO, KO, ABBV, SPYD, VZ, JEPI) in a tech/semis pullback.
Growth also sat on an unmanaged 100%-semis satellite book through the outage. That is regime plus outage, not a
better mechanism. It is turned into backlog #11.

**Tests.**
- Run through `research/shipbar.py`, which evaluates the README auto-ship bar in one pass.
- Primary = full universe, halt on; guardrail = static.
- 16 ideas, 26 configurations. Scripts are `exp_1024b–e.py`, outputs `research/data/exp_1024{b,c,d,e}.txt`.
- New harness features (all off by default, LIVE unchanged at +1084% full / +288% static):
  - score modes `blend`, `hi52`, `trendq`, `mom_r2`, `r2_gate`;
  - `gap_skip`, `rev_skip`;
  - `BROAD_SAT` / `SECTOR_ETF` pools: the 2020 top-30 caps not already held (dividend symbols excluded, so the
    universes stay disjoint), and the SPDR sector ETFs;
  - deeper bar history (2017-04).

| Idea | WF | Windows | Jack | Static | Nudge | Verdict |
|---|---|---|---|---|---|---|
| **Trend quality (126d slope × R²)** | ok, OOS 400% vs 281% | **4/4** | **16/20** | 318% vs 288%, but MDD **36.0 vs 28.9** ✗ | 101d +377 / 151d **−922** ✗ | **Top candidate.** Full +1530% vs +1084%, MDD 40.5 vs 51.4, orders 401 vs 981 |
| mom × R² (126) | ok | 3/4 | **6/20** ✗ | ok | ok | Only the jackknife fails: depends on which symbols are in the pool |
| trendq + band 0.5 | ok | 4/4 | 19/20 | 167% vs 288% ✗ | ok | Static collapses |
| trendq + stop 15% | ok | 4/4 | 16/20 | MDD 35.9 ✗ | ok | Same static-drawdown problem |
| Gap-up skip 3/4/5% | ok | 3/4 | 11/20 ✗ | ok | 3% −954 ✗ | Weak |
| 126+252 momentum blend | ok | 2/4 | 11/20 | ok | — | ✗ |
| 5-day blow-off skip | ✗ | 3/4 | 9/20 | ok | ✗ | ✗ |
| Core = 1 ETF | ✗ | 2/4 | 10/20 | ok | — | ✗ |
| Broad 2020 top caps / + sector ETFs | ✗ | 0/4 | 13–14/20 | ok | — | ✗ Dilutes momentum (W4 −88 pts) |
| Sector ETFs only | ✗ | 0/4 | 9/20 | ✗ | — | ✗ Never selected |
| 52w-high proximity | ✗ | 1/4 | 5/20 | ✗ | — | ✗✗ (2× orders) |
| 4 / 5 satellites | ✗ | 0/4 | 6–7/20 | ✗ | ✗ | ✗✗ |
| trendq 63 / 189, mom×R² 252, R² gate 0.3/0.5, trendq + core 50 / + broad | | | | | | ✗ |

Trend-quality sensitivity (`exp_1024d.txt`, full-period return / MDD; LIVE in brackets):
- **Full universe, halt off:** every window from 101 to 151 days beats LIVE: +960% to +1368% [+570%]. MDD is
  43–51 [46].
- **Full universe, halt on:** 101–139 beat LIVE. 151 sat 1,081 days frozen in the halt, which is the halt
  artefact again.
- **Static universe:** mixed. 101/113 lose (+187/+209% vs +288%), 126–151 win. **MDD is worse in every case,
  by +3 to +10 points.**
- **Orders fall 55–65% everywhere.**

**Verdict:**
- Trend quality is a real improvement on the semis-heavy universe live actually trades: better return, lower
  drawdown, half the commissions, and it survives walk-forward and the jackknife.
- It is **not** robust on the static (honest, low-hindsight) universe, where drawdown is consistently worse.
  So it fails the auto-ship bar and **was not shipped**.
- **Nothing shipped this run.** The ops fix shipped earlier today.
- Top 3 for the user:
  1. trendq, with a decision needed: it is a drawdown tradeoff on the static universe;
  2. mom×R², which needs a jackknife fix;
  3. trendq satellites-only (backlog #1), next week's first test.

**Next:** backlog #1–#4, all aimed at keeping trendq's gain while fixing the static drawdown. Then propose
shadow-mode tracking (#5) to the user.

### 2026-10-31 (Sat, week of 10/26–10/30) — second run of the reworked routine

**Health: OK.**
- Growth is trading again: decisions on all 5 trading days, 8 orders on 10/26.
- No 0-byte state files. Halt not active: equity $4,607 is $756 above the $3,851 halt line.
- The ledger shows $4,681 for 10/30 against $4,607 at the close. That is its scan-time mark, not a state error.
- Tests pass (739) under `venv`. `.venv` is missing `openpyxl`, so pytest fails at collection there; use `venv`.
- Shipped-change checks: 0c207a3a verified and closed; 1fd12930 has hit no trigger (see `shipped_changes.md`).

**Week review.** All 8 orders were on 10/26, the first scan since the outage. Commissions $23.84.

| Closed trade | Realized | Reason |
|---|---|---|
| AEHR 6 @ 53.85 | −$213.53 | stop-loss, already −38% from the outage |
| ALAB 1 @ 257.82 | −$41.97 | not a target |
| MRVL 2 @ 227.54 | −$17.35 | not a target |

- Win rate 0/3, payoff n/a. All three were legacy positions, and the losses were already in the 10/23 equity.
- No stop-out re-entries. Satellites are still 100% semis (AMD, ASX, MU); core is IWM and XLK.
- Cash is $713 (15%). AMD's target is 21% but one share is 11%, because the share count rounds down.

| | Week | Since start |
|---|---|---|
| Growth | −0.6% (−$27) | −7.9% (from $5,000 on 8/12) |
| Dividend | +1.2% (+$383) | +5.5% (from $30,000 on 8/15) |
| SPY | −0.6% | −2.2% |
| QQQ | −2.0% | −4.6% |

Why dividend led by 1.8 points this week:
- The market rotated to defensives: health care ranks #1 and staples #2 of 11 sectors, tech #10.
- Dividend holds ABBV and KO. Growth holds XLK (−2.0%) and AMD (−2.3%).
- Growth paid 0.51% of equity in commissions against about 0.10% for dividend.

Growth matched SPY and beat QQQ. Counterfactual, fresh start 10/26 with $4,634: LIVE −1.25%, momentum −1.52%. Live's
−0.58% was better. It also counts the 10/23→10/26 open move, and it held IWM (+1.3%) where the harness held more XLK
and cash. No sign of execution drift: the satellite picks match.

**Main finding: the harness never modelled the sector tilt, so "LIVE" has been wrong in every earlier log.**
- A fresh harness run picked CRM/MSFT/AAPL while live bought AMD/ASX/MU, so I compared their scores.
- Live's score has `0.1 × sector_tilt` (rank +1 to −1 across 11 sector ETFs by 20-day return relative to SPY), and
  that score drives the confidence gate. With tech ranked #10, every tech stock loses 0.08.
- ±0.1 of score is the same as moving the momentum bar by ±17 points, and it decides who may enter.
- I added `Params.sector_tilt_w` and `harness._sector_tilts`. They match the live 10/29 ranks for tech and
  communication services, and a fresh 10/26 run now picks AMD/ASX/MU like live.
- `shipbar.LIVE_PARAMS` now includes it. `Params()` and `Params(score_mode='trendq')` still reproduce earlier numbers.

| 2020-03 → 10/30 | Halt on | Halt off |
|---|---|---|
| Full, trendq + tilt (true LIVE) | **+1413%**, MDD 40.5, 183 halted days | +968%, MDD 47.2 |
| Full, trendq alone (what 10/24 validated) | +1504%, MDD 40.5, 169 halted days | +941%, MDD 51.1 |
| Static, trendq + tilt (true LIVE) | **+128%**, MDD 38.2, 425 halted days | +273%, MDD 39.5 |
| Static, trendq alone | +313%, MDD 36.0, 46 halted days | +290%, MDD 39.6 |

Trendq's 10/24 static numbers were therefore flattering. On the corrected setup, static momentum (+239%, MDD 30.1) is
ahead of static trendq (+128%), though that gap is largely halt path. No rollback trigger applies; re-check at the
11/21 review.

**Second finding: full-period results on the primary setup are mostly halt path.** LIVE started at $4,600 instead
of $5,000 makes +74%, not +1413%. Most nudge failures below are paths that fall into a frozen halt. I added a paired
capital sweep ($4,000–$6,000 in $100 steps, same rules) as a stress test.

**Tests.** 31 ideas through `shipbar.evaluate` (7 from the backlog, 24 new), then 4 combinations and two paired
capital sweeps on the leaders; outputs in `research/data/exp_1031*.txt`. New
harness features are off by default. `exp_1031_notilt.txt` is the same batch against the old baseline, where conviction
sizing alone falsely passed everything. It failed once the baseline was corrected.

Leaders, against true LIVE:

| Idea | WF | Windows | Jack | Static | Nudge | Sweep beats LIVE (full / static) |
|---|---|---|---|---|---|---|
| **Drop sector tilt** | ok, OOS 392% vs 351% | 3/4 | **8/20** ✗ | 313% vs 128% | w=0.02: −24 ✗ | **21/21, 20/21** |
| **Conviction 40/35/25 + nearest share** | ok, OOS 433% vs 351% | 4/4 | 14/20 | 308% vs 128% | 5 of 6 neighbours −1230 to −1309 ✗ | 12/21, 14/21 |
| **Two satellites** | ✗ | 4/4, W1 MDD +6.0 ✗ | 17/20 | 209% vs 128% | no neighbour tested | 5/21, 19/21 |
| Conviction alone (rounding down) | ✗ | 2/4 ✗ | 11/20 ✗ | 284% vs 128% | ok | 17/21, 18/21 |
| Chase skip 10% | ok | 0/4 ✗ | 10/20 ✗ | 319% vs 128% | ✗ | 15/21, 17/21 |
| Group cap 2 | ✗ | 3/4 | 9/20 ✗ | 284% vs 128% | ✗ | 17/21, 7/21 |

Everything else fails at least three legs: see `exp_1031.txt` and the Done list in `idea_backlog.md`.

Attempts to break the two main leaders:
- **Conviction + nearest share:** jackknife seeds 7/11/23/42/99 give 14/13/12/17/13 on full and 13–15 on static.
  It holds up at $2.50 fees and 15% stop, weakens at $5 fees, and is worse on static with momentum ranking. It
  needs nearest-share rounding on this account size, because the third slot's target ($617) rounds down to zero
  shares of MU. The weight landscape is unstable: 41.5/35/23.5 freezes 20/21.
- **Drop tilt:** the sweep never freezes on full (min +1434%). But halt off it adds nothing (+941% vs +968%, jackknife
  2/20). So it avoids the halt on this history rather than adding return. The jackknife failure is real.

**Verdict: nothing meets the auto-ship bar, so nothing shipped. src/ is unchanged.** The bar's nudge and jackknife
legs were not relaxed, even though the halt explains many failures: changing that is the user's decision.

Top 3 for the user:
1. **Drop the sector tilt**, a one-line growth-only change. Needs the jackknife to go from 8/20 to 13/20, or the user
   accepting that, as with trendq on 10/24.
2. **Conviction sizing + nearest share.** Needs stable neighbours, which probably requires the halt decision first.
3. **Two satellites.** Needs the halt decision, and accepting higher concentration.

**The user's decision:** should the 25% halt keep blocking all orders with no way back? On the static universe in the
capital sweep, the halt roughly halves return (+141% vs +273%) for 1.6 points less MDD, and 16 of 21 paths spend over
300 days frozen. On full it adds return when it escapes, but drops to +74% when it does not. Allowing only exits during
the halt is worse on full (+90%). Live growth is $756 from that line.

**Next:** backlog #5–#8, starting with modelling the remaining live score terms so the baseline is exact.

### 2026-10-31 (later) — halt options, at the user's request

The live halt blocks every order, stops included, until equity is back within 25% of the all-time peak. On a frozen
book only the market can release it. Script: `exp_1031f.py`, `exp_1031g.py`. Outputs in `research/data/`. Tested with a
paired capital sweep ($4,000–$6,000), windows, staggered starts and jackknife. New harness features are off by default.

| Option (sweep medians) | Full return / worst | Full MDD | Static return / worst | Static MDD | Frozen >300d full / static |
|---|---|---|---|---|---|
| Today | +1253% / +74% | 40.6 | +141% / +122% | 37.6 | 4 / 16 of 21 |
| No halt | +968% / +928% | 47.2 | +273% / +260% | 39.2 | 0 / 0 |
| 30% threshold | +990% / +197% | 43.9 | +297% / +287% | 36.3 | 10 / 0 |
| 35% threshold | +992% / +866% | 45.8 | +277% / +258% | 39.2 | 0 / 0 |
| **Freeze, restart after 60 days** | **+1263% / +1095%** | **40.6** | **+258% / +226%** | **35.0** | **0 / 0** |
| Freeze until SPY above 200d | +1023% / +973% | 46.2 | +294% / +275% | 34.9 | 0 / 0 |
| Exits only, restart after 60 days | +834% / +795% | 41.4 | +260% / +238% | 35.9 | 0 / 0 |
| Core only until SPY above 200d | +459% / +416% | 46.1 | +167% / +144% | 29.8 | 0 / 0 |
| Half satellites until SPY above 200d | +731% / +662% | 47.2 | +252% / +228% | 39.0 | 0 / 0 |

The 60-day restart holds at ±20% (48 and 72 days: same freeze counts, MDD within 0.2 points). Over 2023-03→now it
equals today's halt on both universes. At $5,000 on static, today's rule has been frozen since 2025-05-12 and the
restart makes +244% vs +128%. Recommended to the user; not implemented. It is a risk-limit change, so it is the user's call.

### 2026-11-01 (user-requested) — is an earnings blackout worth testing?

**No.** Tiger's earnings calendar gives 1,422 dated reports for 52 symbols back to 2019 (`research/fetch_earnings.py`);
`harness.Params.earn_blackout` (off by default, LIVE unchanged) blocks NEW entries 1..N sessions before a reaction day.
Gaps are large (median 4.4% vs 0.6%), yet only 0.4-1.0% of reactions gap down >20% (past the live stop); stop-outs are not
an earnings phenomenon (0/8 static, 3/13 full); trips that held through earnings were the profit engine (+$13.1k static
vs -$3.7k for the rest). Ship bar for 3/5/8 days: windows 2/4, jackknife 9/20, nudges fail, walk-forward picks LIVE; static
245% vs 244%. Dropped (backlog #13). Side finding: the calendar's `expected_eps`/`actual_eps` make the earnings-surprise
drift idea (#10) testable without Finnhub -- see backlog.

### 2026-11-01 (user-requested) — earnings-surprise drift (PEAD)

**No drift in this universe; no variant passes.** Real consensus vs reported EPS from Tiger's earnings calendar (1,127 reports).
Event study: beat-minus-miss 60d excess return vs SPY -0.7% (static) / -7.5% (full), Spearman -0.02; big misses did best.
Harness: `tq_eps` tilt (magnitude and sign) and an `eps_veto` all fail the bar (jackknife 7/20, 9/20, 2/20; nudges and
walk-forward fail; the veto costs ~400 pts of return). Dropped (backlog #10). Scripts: `earnings_surprise_study.py`,
`exp_1101.py`; harness features are off by default. Not a test of PEAD in general (24 hindsight large caps, little power).

### 2026-11-18 (Wed, covers 11/2–11/17) — third run of the reworked routine

The scheduled runs of 11/07 and 11/14 did not happen, so this run covers the two and a half weeks since the 10/31 run.
Bars were refreshed to 11/17 (8 symbols hit Tiger's 60 kline/min limit and were re-fetched at 2 s spacing). Scripts:
`exp_1118.py`, `exp_1118b–d.py`; outputs in `research/data/exp_1118*.txt`.

**Health: OK, no ops fault.**
- `decision_log.json` has entries for every US trading day 11/2–11/18 (3 scans a day). Growth placed 8 orders.
- Ledger $4,227 (11/17 mark) vs cash $886 + Tiger growth positions $3,350 = $4,236 (11/18 intraday). Matches.
- No 0-byte state files (`news_signal.json` is `{}`, 2 bytes). No halt: equity $4,227 vs the $3,851 line, and the
  ledger has no `halt_tracking`.
- Tests: 768 passed (`venv`).
- Not a bug, worth knowing: on 11/6 the early scans, which use the 11/5 close, flagged AMD (−23.1%) and ASX (−23.7%)
  for stop-loss. The 09:35 scan saw a rebound at the open (AMD −15.5%, ASX −16%) and held them. AMD then recovered to
  $585 on 11/12. Only MU, still −22.8% at the open, was stopped.

**Shipped-change checks.**
- 1fd12930 (trend quality, review due 11/21): no trigger. Lowest equity $4,117 (11/6), above the $3,940 floor.
  Relative check, early: fresh harness start 10/26 at $4,634: momentum + tilt −13.9%, LIVE (trendq + tilt) −11.3%.
  Live actual −8.8%. Live is ahead of the momentum counterfactual by 5.1 points (~$237); the trigger is trailing by
  3 points. Keep it. Close the review at the next run once 11/20 is in.
- b67e50f0 (60-day halt restart): no halt began, so it has not acted. Scans normal and no halt fields in either ledger. Open.

**Review (10/30 close → 11/17 close).** Fills from `TradeClient.get_filled_orders` (`data/fills_2026-10-31_2026-11-19.json`).

| Date | Growth fill | Realized | Why |
|---|---|---|---|
| 11/3 | ASX sell 5 @ 39.44 | −$0.68 | trim to the 21% target |
| 11/6 | MU sell 1 @ 692.86 | −$206.12 | stop-loss (−22.6%, through the 20% stop on the 11/5 gap) |
| 11/6 | IWM sell 1 @ 270.59 | −$19.45 | trim to the 19% target |
| 11/9 | MRVL buy 5 @ 146.03 | | new satellite after MU's stop |
| 11/11 | MRVL sell 5 @ 164.88 | +$88.28 | not a target: CRM passed the gate (confidence 69.2% → above 70%) |
| 11/11, 11/13 | CRM buy 3 @ 214.57, 1 @ 217.80 | | new satellite, then a top-up |
| 11/13 | ASX buy 6 @ 36.68 | | top-up back to target |

- Closed round trips: 2 (MU −$209, MRVL +$85 after commissions). Win rate 1/2, payoff 0.41. Realized −$138.
  Commissions $23.85 on 8 orders, 0.5% of equity. Unrealized on the open book −$316 (11/18 intraday).
- No same-symbol re-entry after a stop. But MRVL, another semi, was bought 3 days after MU's stop.
- Satellites: AMD, ASX (semis), CRM (software). Core: IWM, XLK. The whole book is tech or small-cap beta.

| 10/30 → 11/17 | Period | Since start |
|---|---|---|
| Growth | **−9.7%** (−$454) | −15.5% (from $5,000 on 8/12) |
| Dividend | **+1.4%** (+$434) | +7.0% (from $30,000 on 8/15) |
| SPY | −3.1% | −5.2% (from 8/12) |
| QQQ | −4.9% | −9.2% |

By week: growth −12.0% / +8.9% / −5.7% (11/16–17); SPY −2.7% / +2.6% / −2.9%.

Why growth trails, in numbers. It is a ~2× tech-beta book in a tech and semis sell-off.
- XLK (core): −9.1% over the period. ASX −19.4%, MU −22% to its stop, CRM −15%, MRVL −24%.
- Dividend held health care, staples and energy: ABBV, KO, CVX, plus JEPI/SPYD. XLV +0.2%, XLP +2.3% over the period.
- Fees were 0.5% of equity for growth vs ~0.03% for dividend (3 orders on $32k).
- Growth trails QQQ by 4.8 points. That gap is the semis tilt (ASX, MU) and XLK, which fell further than QQQ.

**Counterfactual.** Harness LIVE, fresh start 11/2 at $4,681: −12.0%, holding XLK/AMD/CRM/ASX like live. Live −9.7%.
Live did better because it held IWM rather than more XLK, and because AMD and ASX were not stopped at the 11/6 open.
No execution drift: the satellite picks match.

**Tests: 26 configurations from 16 ideas through `shipbar.evaluate`.** That is 6 backlog ideas plus 10 new ones,
with END extended to 11/18. Then gated and churn-free variants of the index-core idea, a paired capital sweep, and
the jackknife under 4 more seeds for the 6 leaders. New harness features are off by default; LIVE still reproduces
+1413.2% to 10/31 (+1275.4% to 11/18).

| Idea | WF | Windows | Jack | Static | Nudge | Verdict |
|---|---|---|---|---|---|---|
| Drop sector tilt (b1a) | ok, OOS 365% vs 310% | 3/4 ok | **9/20** ✗ (seeds 7/8/15/11) | 291% vs 224% | +30 ok | jackknife only; sweep 21/21 and 21/21 |
| Conviction 40/35/25 + nearest (b1b) | ok, 388% vs 310% | 4/4 ok | 15/20 (17/17/18/14) | 282% vs 224% | **−420** / +449 ✗ | nudge only; static sweep 10/21 |
| Two satellites (b1c) | ✗ | 4/4, **W1 MDD +6.0** ✗ | 17/20 | 298% vs 224% | ✗ | as before |
| Trend-quality entry gate (b5) | ok | 2/4, W2 MDD +10.9 ✗ | 9/20 ✗ | 294% | ✗ | drop |
| Tilt on extreme ranks only (b7) | ✗ | 1/4 ✗ | 7/20 ✗ | 235% | ✗ | drop |
| Gap-up skip 5% (b12) | ✗ | 1/4 ✗ | 11/20 ✗ | 264% | ✗ | drop |
| Core = QQQ, held (d1) | ✗ (IS picks LIVE) | 3/4, **W2 −20.5 pts, MDD +10.3** ✗ | 19/20 | **374%** vs 224% | n/a | bear-market cost |
| Core = VOO+QQQ, held (d2) | ✗ | 3/4, W2 MDD +9.9 ✗ | **20/20** | **407%** | n/a | bear-market cost |
| **Core = QQQ above 200d else SCHD, held (d4)** | ✗ (IS picks LIVE) | 3/4, **W2 MDD +8.2** ✗ | **20/20** | **340%**, MDD 33.8 vs 35.2 | +3 / +76 ok | top new idea; fails W2 MDD and WF |
| Core = QQQ above 200d else AGG, held (d3) | ✗ | 3/4, W2 MDD +8.0 ✗ | 19/20 | 382% | −17 ✗ | |
| Core QQQ/VOO with the gate kept (c1–c3) | ✗ | 1–2/4 ✗ | 9–16 | 236–280% | | gate kills the edge |
| Core switch with the gate kept (c5) | ✗ | 2/4 ✗ | 17/20 | 297% | ✗ | |
| Core QQQ + momentum exit −10% (c6) | ✗ | 3/4, W2 MDD +7.3 ✗ | 19/20 (20/20/20/20) | 415% | −35 ✗ | also loosens satellites' exit: confounded |
| Sector ETFs as core candidates (n6) | ✗ | 0/4 ✗ | 0/20 ✗ | 200% | | drop |
| Falling-knife entry skip (n7) | ✗ | 0/4 ✗ | 7/20 ✗ | 224% | ✗ | drop |
| Slow sector tilt, 63d ROC (n8) | ✗ (IS picks LIVE) | 3/4 ok | 15/20 (13/13/15/12) | 281% | 50d: −109 ✗ (52d +19, 76d +95) | fragile at 50d |
| Liquidity floor $50M/day (n9) | ✗ | 1/4 ✗ | 0/20 ✗ | 224% | ✗ | drop: it blocks the semis that made the full-universe return |
| Group cooldown after a stop (n10) | ✗ | 0/4 ✗ | 12/20 ✗ | 284% | ✗ | drop |

Paired capital sweep ($4,000–$6,000, 21 starts, to 11/18). Median return; how often it beats LIVE (full / static):

| Config | Full median | Static median | Static MDD | Beats LIVE |
|---|---|---|---|---|
| LIVE | +1137% | +237% | 35.0 | — |
| Drop tilt | +1431% | +294% | 35.7 | 21/21, 21/21 |
| Slow tilt 63d | +1337% | +262% | 35.2 | 21/21, 16/21 |
| Conviction + nearest | +1330% | +246% | 37.2 | 21/21, 10/21 |
| Core QQQ + mom exit −10% | +1346% | **+417%** | 34.9 | 21/21, 21/21 |
| Two satellites | +2892% | +313% | 37.8 | 21/21, 21/21 (5/21 halted > 300 days on full) |

**Main finding: a plain index core beats the trend-ranked core almost everywhere except a 2022-type bear.**
- On the honest static universe it adds +100–180 points with no worse MDD. It wins 19–20 of 20 jackknife universes.
- The cost is window 2 (2021-09→2023-03): −11 to −20 points and 8–10 points more MDD. LIVE's core goes to cash there,
  because nothing passes the confidence gate.
- Walk-forward picks LIVE because the tuning period contains 2022.
- Keeping the gate on the index core (c1–c5) gives up most of the gain. A 200-day switch to SCHD/AGG only recovers
  about 2 points of the W2 drawdown.
- That is the same tradeoff as dividend's broad, low-turnover book. It is a real tradeoff, not a bug fix, so it is
  for the user.

**Verdict: nothing meets the auto-ship bar; nothing shipped; src/ is unchanged.** Ranked top 3:
1. **Core = QQQ above its 200d SMA, else SCHD, held through momentum dips (d4).** Jackknife 20/20, static +340% vs
   +224% with lower MDD, nudges ok, 3/4 windows. Needs: W2 MDD to improve by 3.2+ points (a faster risk-off rule,
   e.g. 100d or dual momentum), or the user accepting deeper bear-market drawdowns for more bull-market return.
2. **Drop the sector tilt.** Passes walk-forward, windows, static and nudges; capital sweep 21/21 on both universes.
   Needs: jackknife ≥13/20 (it gets 7–15 across 5 seeds), or the user accepting that, as with trendq on 10/24.
3. **Conviction sizing 40/35/25 + nearest share.** Passes all but nudges. Needs a stable weight neighbourhood;
   one neighbour still lands on a −420-point path.

**Next:** a faster risk-off for the index core (QQQ 100d SMA, or QQQ vs AGG 6-month dual momentum) to fix W2.
Shadow-track d4 and drop-tilt against live (backlog #9).

### 2026-11-21 (user-requested) — "buy big when the S&P is down 20%?"

Context: S&P 6,910 = -11.6% from its 6 Oct high (7,819), VIX 35.9, 6% below its 200-day; Nvidia's CEO resigned 12 Nov
(8-K). Study on S&P price 1950-2026 (`research/dip_buy_study.py`, data from Yahoo chart API, cached under data/index):
- 11 first -20% crossings since 1950. Median 1y forward +22.9% (vs +9.4% any day), 73% positive -- but 1973, 2001 and 2008
  had a 1y of -28% / -1% / -29% and a further fall of -35% / -34% / -46% after the trigger. 36% of triggers fell >=10% more.
- 11 of 27 first -10% crossings (41%) went on to -20%.
- $1/month savings, 1950-2026, terminal wealth vs investing at once: wait-for--20% = 87% (cash at 0%) / 94% (cash at 3%);
  wait-for--30% = 64% / 82%; ladder -10/-20/-30 = 96% / 98%. Waiting never beat steady investing: triggers are rare
  (peak idle cash 12-20 YEARS of savings for the -20% rule).
- Other signals, 1990+: VIX>=30 (n=22) median 1y +15.3%, further fall -7%, worst -43%; VIX>=40 (n=10) +22.9%, 80% positive;
  200-day reclaim while -10% down (n=15): 93% positive 1y, median further fall -4%, worst -19% (best-behaved).
  Nothing in this set PREDICTS a correction; the useful ones confirm a turn after the fact.
- Our own system: live config over 2020-02..12 = +69% static / +77% full (maxDD 35-38%, 11-16 halted days); over 2022 = -14% /
  -25%. It already buys rebounds through trend ranking. Live now: capital $3,953 = 23% below the $5,135 peak, ~$100 above the
  25% halt line ($3,851); holdings CRM -15.6%, AMD -16.4%, XLK -19.5% (core, 0.5 pt from the 20% stop), IWM -6.8%, cash $1,597.
  A halt blocks buys AND exits for 60 days, i.e. exactly when a dip-buy would matter (H12). Idea #18 queued.

### 2026-11-21 (user decision) — exits go through the drawdown halt (growth only)

Shipped on the user's instruction, not on the ship bar: `RiskConfig.halt_allows_exits=True` for growth. While halted, a
stop-loss / momentum / short-stop exit is approved; buys, rotation sells and trims stay blocked. Dividend unchanged.
Backtest, live baseline (halt_reset=60) 'all' vs 'exits_ok': static $5k +244% -> +273% (MDD 35.2 -> 35.8, halted days
114 -> 73); full universe +1413% -> +866% (MDD 40.5 -> 41.4); full-universe windows [137,26,28,239] -> [99,9,28,218],
W2 MDD 33.8 -> 41.7. Mixed: it helps the static book, hurts the semis-heavy full one (a frozen book rode the V-shaped
rebounds; 10/10 research already found exits_ok worse). Revert = `halt_allows_exits=False` in portfolio_profiles.py.
`shipbar.LIVE_PARAMS` now carries `halt_mode='exits_ok'`, so new ideas are compared against the shipped behaviour.

### 2026-11-21 (user-requested) — do the McClellan / High-Low Index scripts add a buy-the-dip signal?

Data: official NYSE/Nasdaq breadth history is paywalled (Barchart, McClellan Oscillator site) and Stooq is behind a bot check, so
breadth was REBUILT from a 133-large-cap panel (`fetch_breadth_panel.py`, Yahoo adjusted closes 2000-2026; today's survivors only):
advancers/decliners from daily moves, new 52-week highs/lows from closes. Study: `breadth_study.py` -> `data/breadth_study.txt`.
Forward = S&P price return after the first trigger of each episode (>=63 days apart), 2001-2026; baseline any day: 3m +3.3%, 1y +11.9%.
- McClellan osc < -80 (script 1): fires on 4% of days, n=33; 3m median +3.2% (69% up), 1y +13.0%. **No edge** over any day. < -100: 3m +4.9%, 1y +14.7%.
- High-Low 10d SMA < 5 (script 2): n=12; 3m +8.2% (75% up), 1y +15.5% (67% up); the "cross back above 5" buy cue is weaker (3m +6.2%, 1y +10.4%).
  Loosening to < 10 and requiring the S&P to be >= 10% down: n=12, 3m +9.2%, 85% up, 1y +20.4% -- best row, but thresholds were chosen
  after looking and the 12 events are mostly one cluster per bear market.
- For comparison: VIX >= 30 (n=17) 3m +5.0%, 1y +15.5%; reclaim of the 200d average while -10% down (n=14) 93% up at 1y, worst further fall only -19%.
  No signal avoided the next leg down: median further fall -4% to -5% for all, worst -36% to -40% (2008, 2020).
- Now (11/20): osc -95 (first < -80 trigger on 11/19), HiLo 10d SMA 60, i.e. not a washout in the High-Low sense. S&P -11.6%, VIX 35.9.
Verdict: not worth wiring in. Script 1 is noise; script 2 has a mild, small-sample edge no better than VIX or the 200d reclaim already queued in #18.
Queued as backlog #21 only if real breadth data becomes available.

### 2026-11-21 (Sat, covers 11/16–11/20) — weekly routine: index core f1 SHIPPED

Bars refreshed to 11/20. Scripts: `exp_1121.py`, `exp_1121b.py`; outputs `research/data/exp_1121*.txt`. A separate session
shipped the user's halt change (d47948f8, `halt_allows_exits`) during this run, which moved `shipbar.LIVE_PARAMS` to
`halt_mode='exits_ok'` (full-universe LIVE +1129% → +712%). That session's commits also swept up this run's in-progress
`exp_1121*` files and harness features (all off by default). Every idea was therefore run against **both** baselines.

**Health: scans OK; equity at the halt edge.**
- `decision_log.json`: 3 scans on every trading day 11/16–11/20. 1 growth fill (ASX stop, 11/20).
- Ledger $3,953 (11/20 scan mark) vs cash $1,597 + Tiger growth positions at the scan. Matches. 11/20 close: $3,854
  (AMD 1, CRM 4, IWM 2, XLK 4 = $2,256, plus cash).
- No 0-byte state files; no halt. **But $3,854 is $3 above the 25% halt line ($3,851)**. Monday's open decides.
- Tests: 768 passed at the start, 782 after this run's change (+3 from the other session's ship, +11 here).

**Shipped-change checks.**
- 1fd12930 (trendq), 4-week review: the relative test passes (live −16.8% from ship vs the momentum counterfactual −21.9%,
  +5.1 pts), so keep it. The **drawdown trigger ($3,940) was hit on the 11/20 close**, but the revert was **not executed**:
  over the same days the revert target did worse in the harness (−21.9% vs −19.6%), and this was the user's own ship.
  Flagged to the user.
- b67e50f0 (60-day restart): no halt yet. d47948f8 (exits through the halt, the user's call): added to `shipped_changes.md`.

**Review (11/13 close → 11/20 close).**

| | Week | Since start |
|---|---|---|
| Growth | **−12.7%** ($4,416 → $3,854) | −22.9% (from $5,000 on 8/12) |
| Dividend | **−2.6%** ($32,176 → $31,354) | +4.5% (from $30,000 on 8/15) |
| SPY | −8.6% | −10.7% |
| QQQ | −10.5% | −15.9% |

- Fills: ASX sold 25 @ 28.52 on 11/20 (stop), −$253.56 realized, $2.99 commission. 1 trip, 0 wins. No re-entries.
- Unrealized at the close: AMD −$101, CRM −$145, IWM −$42, XLK −$158.
- Why growth trails: it is 100% tech and small-cap beta. XLK −12.5%, AMD −20.5%, CRM −17.1%, ASX −26.1%, IWM −7.5% this
  week. Dividend holds ABBV/CVX/KO/JEPI/SPYD with ~31% cash.
- Counterfactual: harness LIVE from 11/2 at $4,681 is −20.3% vs live −17.7%, with the same names. No execution drift.
  From 10/26: harness −19.6%, live −16.8%.

**Tests: 12 configurations from 11 ideas**, through `shipbar.evaluate` against both baselines, END 11/21.
Diffs are vs the new LIVE / the old LIVE.

| Idea | vs new LIVE (exits_ok) | vs old LIVE (halt blocks all) | Verdict |
|---|---|---|---|
| e1 core QQQ>100d else SCHD | PASS (812% vs 712%) | 2/4, W2 MDD +6.5, nudges −128/−125, WF ✗ | fragile |
| e2 dual momentum QQQ vs AGG 126d → SCHD | 2/4, W2 MDD +6.4 | 2/4, W2 MDD +11.5 | ✗ |
| e3 core QQQ>200d else cash | PASS (979%) | 3/4 but W2 MDD +6.7, nudge −3.9, WF ✗ | → band |
| e3b same at 100d | PASS (831%), static 206% vs 219% | 1/4, nudge −194 | ✗ fragile |
| e4 QQQ+SCHD fixed core (learn from dividend) | 2/4, WF ✗ | 2/4, W2 MDD +9.1 | ✗ |
| e5 ≤1 semi while semis trail SPY | 1/4, jack 6/20 | 0/4, jack 4/20 | ✗ |
| e6 no new satellite with 63d vol > 70% | 269%, jack 1/20 | 380%, jack 1/20 | ✗✗ |
| e7 satellite must beat QQQ momentum +5% | 0/4 (barely binds) | 0/4 | ✗ |
| e8 d4 + core 50% | 2/4, nudges ✗ | 2/4, jack 4/20 | ✗ |
| **f1 core QQQ>200d with ±2% band, else cash** | **PASS**: 971% vs 712%, MDD 40.5 vs 41.4 | **PASS**: 1329% vs 1129% | **shipped** |
| f2 same, SCHD instead of cash | PASS (951%) | WF picks LIVE | runner-up |
| f3 band 4% | PASS (990%) | nudges −73/−72 | ✗ vs old |

**Trying to break f1** (`exp_1121b`):
- SMA-length nudges 160/240: +411/+215 vs new; +212/**−68** vs old. That 240d nudge vs the old baseline is its only failed check.
- Capital sweep $4k–$6k: beats LIVE 21/21 on full and 21/21 on static vs new; 21/21 and 20/21 vs old. Static median
  +274% vs +209%, MDD 32.3 vs 35.9.
- Jackknife seeds 11/23/42/99: 20/20/20/20 vs new; 18/19/20/19 vs old.
- Static rolling windows: W1 +140% vs +115%, W2 −16.9% vs −14.6% (MDD +2.1), W3 +58.3% vs +56.4%, W4 +11.5% vs −2.7%.
- Recent weakness: 2025-01 → now +75.7% vs +84.0%. 2026 YTD +53.9% vs +43.8%. Since 10/26: −15.7% vs −19.6%.
- Live dry run (read-only `run_scan` on real Tiger data): the core is in cash ("QQQ is below its 200d SMA band"). IWM is sold
  as "no longer a target". XLK is sold on its own −21% stop. Satellites unchanged.

**Mechanism.** The trend-ranked core picks 2 of 9 ETFs (lately IWM + XLK, i.e. narrow sector bets), and it only goes to cash
when nothing passes the confidence gate. QQQ is the broad index. Held through its uptrend it beats that pick in bull markets,
and the 200d filter exits in a bear as the gate did. The hysteresis band removes the 2022 whipsaw, which cost the plain 200d
switch 8 points of drawdown on 11/18. That was 3–5 crossings of the SMA within ±2%.

**Caveat, multiple testing.** About 25 index-core variants over two runs. The band was added after the plain switch failed W2.
Mitigation: a broad plateau (band 1.6–4%, length 160–240 all beat LIVE on the live baseline), 21/21 capital paths, and 20/20
jackknife on 5 seeds. Live measurement plan and rollback trigger are in `shipped_changes.md`.

**Top 3 after f1:**
1. Park risk-off cash in T-bills (#27).
2. f1 with VOO+QQQ as the risk-on core (#28).
3. Drop the sector tilt (#3; still jackknife 7–15/20).

### 2026-11-24 (user-requested) — the "scan / trend stack / relative strength" checklist (liquid growth, ADR>4%, EMA9>EMA21>SMA50>SMA200, beats QQQ)

Overlap check first: step 3 (relative strength vs QQQ) was already tested on 11/21 (e7 `sat_rs`: 0/4 windows, no change), the 200d leg
as an exit on 10/17 (H16a: loses with the halt on) and as a SPY entry gate (H7: no help); trend-quality ranking already picks names
that out-trend the index. NEW this run (harness: `ma_stack`, `adr_min`, `stack_exit`; `min_dvol` existed): `exp_1124.py` -> `data/exp_1124.txt`,
all through the ship bar against the CURRENT live config (incl. the 11/21 index core). Baseline full +1004% / MDD 40.5, static +298% / MDD 31.6.
| Idea (satellite entries unless noted) | Full | Static | Windows / jackknife | Verdict |
|---|---|---|---|---|
| Full stack close>EMA9>EMA21>SMA50>SMA200 | +850% (MDD 44.9) | +209% | 2/4, 3/20 | worse everywhere |
| Half stack (no EMA9) | +763% | +216% | 1/4, 1/20 | worse |
| Above 200d only ("deal breaker") | +1101% (MDD 38.7) | +292% | 3/4, 8/20 | ~neutral, fails jackknife |
| ADR20 >= 3/4/5% (center 4%) | +1933% (MDD 39.8) | +191% (MDD 39.5) | 3/4, 8/20 | helps full, hurts static: not robust |
| Dollar volume >= $0.3/1/2B (center $1B) | +344% | +342% | 2/4, 0/20 | kills the full universe: mid-cap rockets (AEHR, ACMR, ALAB) drive the return |
| Whole checklist (full stack + ADR 4% + $1B) | +197% | +160% | 1/4, 0/20 | far worse |
| Exit a satellite below its 200d | +1069% | +305% | 2/4, 10/20 | ~neutral |
| Exit a satellite when EMA21 < SMA50 | +200% | +27% | 0/4, 0/20 | 1,374 orders: whipsaw |
| Momentum beats QQQ by 2/5/10 pts (re-run) | +953% | +298% | 0/4, 6/20 | no change |
Verdict: nothing passes; nothing shipped. The checklist is a swing-trader's SCAN; our trend-quality ranking already does steps 2-3 more
smoothly, and its liquidity/range filters cut the very names that produce the return.

### 2026-11-24 (user-requested) — "be very aggressive": the aggression frontier

Scripts: `exp_1124b.py` (one lever at a time, $5k from 2020-03, static + full universe) -> `data/exp_1124b.txt`; `exp_1124c.py` (ship-bar checks
on the best three) -> `data/exp_1124c.txt`. Baseline = current live config (incl. the 11/21 index core): static +298% / MDD 31.6, full +1004% / MDD 40.5.
Levers that BUY return (static / full return, MDD): **2 satellites instead of 3: +377% / +1890%, MDD 35.6 / 42.4 with the 35% cap unchanged**
(raising the cap to 40-50% adds nothing); core 20 / sat 80: +442% / +1542%, MDD 32.1 / 47.3 (ship bar: jackknife 19/20, static ok, nudges ok,
fails only the drawdown tolerances, window dMDD up to +6.7); both together (core 20/sat 80, 2 sats, cap 40%): +673% / +4312%, MDD 36.8 / 47.8;
core 0 / sat 100 with 2 sats: +645% / +3962%, MDD 50 / 58 (fails every MDD check).
Levers that do NOT: confidence gate 60/50 (flat/worse), stop 25-30% (flat; full +1095% at 25 but static -25 pts), dropping the momentum exit (+14 / +42, small),
no halt (+12 / -4 pts, MDD +5: the halt is cheap insurance), sweeping idle cash (commissions: 841-1050 orders, worse), 4-5 satellites (worse),
3x TQQQ as the core above its 200d (static +514% MDD 32, but full +890% MDD 49: mixed).
Not tested: margin/leverage, options. Single 6.7-year path, mostly bull: expect the drawdown column more than the return column.

### 2026-11-27 (user-requested) — the "inchworm" idea (cut the C+ trades, keep base hits, then chase A+)

Scripts: `inchworm_study.py` (every closed round trip of the CURRENT big-bet config, with entry-time features) -> `data/inchworm_study.txt`,
`data/inchworm_trips_*.csv`; `exp_1127.py` (trip-level "drop the worst tercile" + top-rank weighting) -> `data/exp_1127.txt`.
- **The return distribution is not a bell curve.** Skew +2.6 (static, 74 trips) / +8.9 (full, 111 trips); win rate 64% / 56%, median trip +2% / +1%.
  The best 5 trips make 88% / 76% of all log-return; removing the A+ trips (> +60%) turns the full-universe total from +8.58 to -0.98.
  "Keep only the base hits (-5..+25%)" earns +2.45 / +2.08 log vs +3.73 / +8.58 for everything: base hits alone do NOT carry this system.
- **The left tail exists** (stop-outs: 8 / 16 trips at about -24%, -2.1 / -4.5 log) **but is not identifiable before entry.** Every feature that
  marks the worst tercile (63d vol, ADR, extension, jagged R2, weak 21d, gap-up, far from highs) marks the best tercile too: dropping the worst
  tercile removes more profit than loss in 17 of 18 cases (trip-level upper bound, no slot replacement). The one exception, skipping entries
  extended above their 20d SMA, is +0.26 log on full and -2.4 on static. QQQ below 200d at entry: static -0.18 log (16 trips), full +2.66 (22 trips): sign flips.
  Already-tested entry filters agree (vol cap, ADR, MA stack, chase/knife/gap skips, regime gates: all failed the bar).
- **Top-rank conviction weighting fails the control:** 60/40, 70/30, 80/20 (rank-1 bigger) static +495 / +377 / +293% vs +658% live; the REVERSED 40/60
  control gets +643%, i.e. the order of the two picks carries no information. Full is flat/mixed (+13026 / +14636 / +13789% vs +12969%, worst start 1311 / 1105 / 929 vs 1293).
  One satellite x100%: +125% static, MDD 82. Nothing shipped.
Verdict: the live system already is an inchworm: the 20% stop is the "eliminate the C+" step and the A+ are the whole profit. Nothing to add.

### 2026-11-28 (weekly routine) — first week of big-bet mode; 14 ideas + 3 variants, none pass; a ledger bug in order booking

Scripts: `exp_1128_review.py` (counterfactual), `exp_1128.py` (10 ideas), `exp_1128b.py` (try to break k1), `exp_1128c.py` (futures-ETF
exclusions through the bar), `exp_1128d.py` (4 re-tests under big-bet) -> `data/exp_1128*.txt`. New harness features, all off by default
(LIVE reproduces: full +13,321.5% / static +681.1%, $5k 2020-03..2026-11-27): `sat_exclude`, `no_add_below`, `riskoff_confirm`, `near_high`, `stage`.

**Health: OK.** Decisions logged every weekday 11/20–11/27 (11/26 was Thanksgiving, scans ran and held). Growth filled 7 orders (11/20, 11/23,
11/24). No 0-byte state files. Halt off by design (no 'Max drawdown' reasons since 11/24). Pytest 808 passed. Event guard: `event_flags.json`
as of 11/27 (NVDA 8-K items 5.02/9.01, not blocking); no guard rejects. Growth ledger: cash_reserve $167 + CRM 10 / USO 14 at the close ($3,911)
= $4,078, vs my own fill-by-fill cash walk $149 + $3,911 = $4,060: OK.
**Ledger bug found (dividend's state; the code is shared):** `order_execution.py` books the SIZING ESTIMATE as cash spent whenever an order is
not FILLED two seconds after placement (lines ~100–104), including orders that are then EXPIRED/rejected. Dividend's XOM buys on 11/23 (29 sh)
and 11/24 (25 sh) were rejected by Tiger ("This stock can only be closed") yet debited ~$4,665 and ~$3,953 of phantom cash: the dividend ledger
shows ~$23.4k while its real value is ~$32.0k, so it now sizes everything ~27% too small. Growth is exposed to the same path (any rejected
growth buy). Not fixed here: `order_execution.py` and dividend state are off-limits to this routine; flagged to the user.

**Review (11/20 close → 11/27 close).**

| | Week | Since start |
|---|---|---|
| Growth | **+5.8%** ($3,854 → ~$4,078) | −18.4% (from $5,000 on 8/12) |
| Dividend (real value, phantom XOM debits added back) | **+2.1%** ($31,354 → ~$32,010) | +6.7% (from $30,000 on 8/15) |
| SPY | +5.6% | −5.7% (from 8/12) |
| QQQ | +7.0% | −10.1% |

- Fills: ASX stop (11/20, −$253.56), XLK stop (11/23, −$112.32), IWM not-a-target (11/23, −$29.96), AMD stop (11/24, −$118.16); buys USO 6 + 8,
  CRM 6. 4 round trips closed, 0 wins, realized −$514, commissions $20.87 (7 orders). No stop-out re-entry within 10 days.
- Book now: CRM 10 (~49%, software) + USO 14 (~48%, crude-oil futures ETF). Unrealized CRM +$9, USO +$36 (Tiger marks).
- Why growth trailed since inception: 100% tech/small-cap beta into a −15% QQQ drawdown, 3 stop-outs in a week (each ~10% of equity in
  big-bet mode), vs dividend's defensive names + ~30% cash. This week growth beat dividend, roughly matched SPY, and trailed QQQ (USO −1.3%).
- Counterfactual: harness LIVE (big-bet) fresh from 11/20 at $3,854: +4.2% ($4,015), same CRM 10 / USO 14 book; the long 2020 path holds the
  same two names. Live +5.8% is ahead (its CRM was already partly held). No execution drift. Pre-11/24 index-core config over the same days: +2.8%.

**Shipped-change checks.** 1ae75acc big-bet: drawdown from the $5,135 peak is 20.6%, vs the 60% trigger; live tracks the harness. 1dc93d27
halt off: never halted. 1d78a173 event guard: refreshing, no wrong blocks, no spam seen. 039bc977 index core: dormant since big-bet
(core_pct=0), so its 12/19 review is moot. 1fd12930 trendq: next 4-week check 12/19. b67e50f0 / d47948f8: dormant (halt off).

**Tests vs current LIVE (big-bet, halt off), END 11/28.** Baseline full +13,321% / MDD 62.3, static +681% / MDD 57.6.

| Idea | Full | Static | Windows / jack / nudge / WF | Verdict |
|---|---|---|---|---|
| k1 no commodity ETFs as satellites (CPER/DBC/GLD/SLV/UNG/USO) | 13,042% (MDD 65.9) | **1,378%** (52.2) | 2/4 (W2 MDD +10.8), 16/20, nudge ✗, WF picks LIVE | ✗, but see m2 |
| k2 no top-up into a name >10% below cost | 13,711% | 582% | 1/4, 4/20 | ✗ |
| k3 below QQQ 200d, new satellites need +21d | 10,649% | 605% (48.4) | 1/4, 2/20 | ✗ |
| k4 group cap 1 (2 sats from 2 GICS groups) | 3,550% | 515% | 0/4, 2/20 | ✗✗ |
| k5 63d corr cap 0.7 | 7,757% | 771% | 1/4, 5/20 | ✗ |
| k6 half satellites to cash below SPY 200d | 9,501% | 520% | 0/4, 4/20 | ✗ |
| k7 trend window 189d | 2,440% | 346% | 0/4, 2/20 | ✗✗ |
| k8 entry within 15% of 63d high | 4,740% | 333% | 0/4, 2/20 | ✗✗ |
| k9 staged entry (half, rest after 5 sessions) | 9,649% | 475% | 0/4, 2/20 | ✗ |
| k10 three satellites | 2,268% | 560% | 0/4, 3/20 | ✗✗ |
| n1 drop the sector tilt (backlog #3) | 11,411% | 591% | 2/4, 8/20, WF ✗ | ✗ (dropped) |
| n2 rank buffer 1 | 3,388% | 774% (MDD 44.4) | 0/4, 4/20 | ✗ |
| n3 swap margin 0.05 | 6,086% | 540% | 0/4, 1/20 | ✗ |
| n4 stop 15% | 12,693% (MDD 59.2) | 674% (51.2) | 1/4, 8/20, nudge ✗ | ✗ |
| **m2 no USO/UNG (single-commodity futures ETFs)** | **13,975%** | **1,034%** (52.3) | 2/4 (W1 −38, W2 −8 pts, W2 MDD +5.9), **16/20**, nudges ok, **WF picks LIVE** | candidate #1 |
| m1 no UNG | **15,941%** | 940% (52.3) | 1/4 (W3 tie), 14/20, nudge ok, WF picks LIVE | candidate #2 |
| m3 no USO/UNG/CPER | 13,975% | 1,045% | as m2, nudge (adding DBC) ✗ | = m2 |

**Trying to break m2** (`exp_1128b/c`): paired capital sweep $4.0k–$6.0k: beats LIVE on 21/21 paths in BOTH universes; 4 start dates: 4/4 in
both (static 1034/268/137/262% vs 681/145/62/131%; full 13975/4012/1378/2684% vs 13322/3926/1330/2079%). Static windows 3/4.
In LIVE's own trades UNG lost −$6.1k (static) / −$12.8k (full) and USO −$3.5k / −$2.9k, vs a final $39k / $671k.
**Why it still fails:** walk-forward. In 2020-03..2023-03 the same trades were roughly flat (UNG +$0.5k static / −$1.1k full; USO −$0.1k / −$0.2k),
so the in-sample period alone would not have chosen the exclusion, and W1/W2 (2021–22 energy rally) cost 38 / 8 points. The evidence is all
after 2023: hindsight risk. **Mechanism (ex ante, documented since 2009):** USO and UNG hold rolling front-month futures; in contango the roll
loses money every month, so their price trends are spikes on supply shocks that mean-revert, and a 126d trend-quality rank picks them late.
GLD/SLV are physically backed (no roll), DBC is diversified. Not shipped: it fails the bar. **Proposed to the user**: it is a universe rule
with a known mechanism, and today it would sell USO (~48% of growth) on the next scan.

**Meta-finding.** In big-bet mode (2 positions at 50%, no halt) the full-period path is chaotic: small changes move the 6.7-year result by
±50%, and almost every entry or ranking tweak loses 0–2/4 windows and 1–5/20 jackknife universes. The remaining levers are WHAT can be
held (universe), not how to time it.

**Top 3:** 1) m2 no USO/UNG — needs a walk-forward pass, or the user's call. 2) m1 no UNG only — fails windows 1/4 (W3 tie) and WF; smaller
change. 3) n4 stop 15% — lowers MDD (static 51 vs 58, full 59 vs 62) for flat return; fails jackknife 8/20 and windows 1/4.

### 2026-11-29 (user-requested) — 23-hour US trading (from 2026-12-06)

Not backtestable: our bars are regular-session only and Tiger has no useful overnight history (overnight quotes are permission-denied here).
Adopted: stay regular-hours, pin daily bars to the regular session. Parked in `idea_backlog.md` #32-#34 (overnight stop check, overnight-move alert,
earlier-than-9:35 entry) until there is data: capture a few months of overnight bars/quotes first, then test against the 9:35 fills.

Follow-up checks on existing daily bars (`exp_1129.py` -> `data/exp_1129.txt`): (A) stop-outs by weekday: full 8 of 17 filled on a Monday (20% expected; Friday's
drop plus the weekend gap), static only 1 of 8 (Friday 5 of 8): not consistent, so no evidence for a weekend-specific stop rule. (B) The return is earned overnight:
satellites average +7.7 / +11.2 bp/day close-to-open vs +2.4 / +2.0 open-to-close (76-85% of the total); while the bot holds a name: overnight +8.4% / +7.5% per trip vs
intraday -0.9% / +4.2%. (C) Upper bound for acting earlier, scan and fill at the PRIOR CLOSE instead of the 9:35 open: worse in all 8 comparisons (static 607/91/49/110% vs
658/138/58/124%; full 6683/1960/645/990% vs 12969/3820/1293/2022%). Optimistic proxy and still no better, so "enter/exit earlier than the open" (backlog #34) is dropped; the
cause is not isolated (the compounding two-name book is path dependent), so treat it as no evidence for, not proof against.

### 2026-12-05 (weekly routine) — 15 new ideas vs big-bet LIVE, none pass; XLE-for-USO/UNG (c1) is the new top candidate

Scripts: `exp_1205_review.py` (benchmarks + counterfactual), `exp_1205.py` (8 ideas), `exp_1205b.py` (7 ideas), `exp_1205c.py` / `exp_1205d.py`
(trying to break b5/c1) -> `data/exp_1205*.txt`. New harness features, all off by default (LIVE reproduces 11/28 exactly: full +13,321.5% /
static +681.1% to 11/28; to 12/05: full +12,786% / MDD 62.3, static +647% / MDD 57.6): score_mode `tq_accel`, `martin`, `tq_skip`, `tq_fip`;
`fip_min`/`fip_win`, `max_ret_skip`, `cap_set`, `riskoff_beta`, `vol_target`; universe suffixes `+energyeq`, `+xle`, `+xlb`.

**Health: OK.** Decisions logged every weekday 11/30–12/04 (3 scans/day). 0 growth fills: by design, both scans held CRM + USO (top-2 trend
quality every scan; META/TSLA/AMZN/MSFT shortlisted below the 70% gate). No 0-byte state files. Halt off by design (no drawdown reasons).
Pytest 809 passed. Event guard: `event_flags.json` as of 12/04, no events, no guard rejects. Ledger $3,907.50 (12/04 scan mark) vs Tiger
cash_reserve $167.26 + CRM 10 × $178.60 + USO 14 × $138.37 = $3,890.44: OK. Dividend's phantom-cash ledger bug (11/28) is still unfixed.

**Review (11/27 close → 12/04 close).**

| | Week | Since start |
|---|---|---|
| Growth | **−4.6%** ($4,078 → $3,890) | −22.2% (from $5,000 on 8/12) |
| Dividend (real value: ledger + the ~$8.6k phantom XOM debits) | −0.5% (~$32,010 → ~$31,850) | +6.2% (from $30,000 on 8/15) |
| SPY | −0.0% | −5.8% |
| QQQ | +0.5% | −9.6% |

- No trades, so no closed trips, commissions $0. The whole move is CRM −9.1% (earnings week: the 12/03 mark fell ~$295) vs USO +0.6%.
  Unrealized now CRM −$202, USO +$34. Concentration: one software name + one crude-oil futures ETF, 46%/50%.
- Why growth trails dividend: same as last week (two 50% bets in a −10% QQQ tape vs dividend's 5 defensive names). The 7.5-pt gap since
  August is mostly the three stop-outs of 11/20–11/24 (−$484) plus CRM's earnings drop.
- Counterfactual: the harness path held from 11/20 at $3,854 holds the same CRM 10 / USO 14 and ends at $3,846 (−0.2%); live is $3,890
  (+0.9% over the same span): no execution drift. A FRESH harness start on 11/30 would buy META + USO (−1.4%): live keeps CRM because
  it is already held and still ranks top-2. Pre-11/24 index-core config from 11/20: −0.5%.

**Shipped-change checks.** 1ae75acc big-bet: drawdown from the $5,135 peak is 24.2% vs the 60% trigger; live tracks the harness. 1dc93d27
halt off: never halted. 1d78a173 event guard: refreshing daily, no wrong blocks. 039bc977 index core: dormant (core_pct=0). 1fd12930
trendq: review 12/19. b67e50f0 / d47948f8: dormant (halt off).

**Tests vs current LIVE (big-bet, halt off), END 12/05.**

| Idea | Full | Static | Windows / jack / nudge / WF | Verdict |
|---|---|---|---|---|
| a1 trend acceleration (trendq + 0.5 × (tq63 − tq126)) | 8,263% (MDD 54.1) | 632% (**41.6**) | 1/4, 3/20, nudge ✗, WF ✗ | ✗ (lower MDD only) |
| a2 Martin ratio rank (126d return / ulcer index) | 888% | 233% | 0/4, 1/20 | ✗✗ (618 orders) |
| a3 frog-in-the-pan gate (126d up−down days ≥ 5%) | 13,545% (58.8) | 658% (52.1) | **3/4**, 4/20, nudge ✗, WF ✗ | ✗ |
| a4 MAX/lottery skip (21d max daily ret > 10%) | 3,152% | 399% | 0/4, 3/20 | ✗✗ |
| a5 at most 1 commodity ETF among satellites | 10,944% | 619% | 0/4, 6/20 | ✗ |
| a6 weekly scan (cadence 5) | 9,304% | 327% | 1/4, 8/20 | ✗ |
| a7 risk-off (QQQ<200d): new sats need 63d beta < 1 | 14,279% (60.6) | 520% | 2/4, 9/20, nudge ✗, **WF ok** | ✗ |
| a8 min 3y history | 3,144% | 436% | 0/4, 2/20 | ✗✗ |
| b1 skip-month trendq (126d ending 21 sessions ago) | 3,491% | 328% | 1/4, 1/20 | ✗✗ |
| b2 trendq × (1 + 5 × FIP) | 6,673% | 593% (46.1) | 1/4, 6/20 | ✗ |
| b3 FIP gate on 63d | 4,445% | 466% | 1/4, 3/20 | ✗ |
| b4 sector ETFs as satellites (re-test) | 6,415% (75.9) | 197% | 1/4, 1/20 | ✗✗ |
| b6 2020 top-30 caps as satellites (re-test) | 3,139% (77.2) | 85% | 0/4, 0/20 | ✗✗ |
| b7 vol-managed satellites (× min(1, 20%/SPY vol)) | 7,914% | 384% | 0/4, 0/20 | ✗✗ |
| **b5 XLE + XLB in, USO/UNG out** | **15,622%** (62.2) | **915%** (52.1) | **3/4, 19/20**, WF ✗ | candidate |
| **c1 XLE in, USO/UNG out** (= b5: XLB is never picked on full) | **15,622%** | **915%** | **3/4, 16/20** (seeds 11/13/17: 13, 15, 17), WF ✗ | **candidate #1** |

**Trying to break c1** (`exp_1205c/d`). Decomposition: XLE alone does all the work; XLB adds nothing on full and is slightly worse on static
(979% vs 1,020% for m2). Adding XLE while KEEPING USO/UNG is worse (static 471%, full 12,554%): the gain needs both halves. Paired capital
sweep $4.0–6.0k: c1 beats LIVE on **21/21** paths in both universes (median full 15,575% vs 12,748%, static 915% vs 638%); start dates
**4/4** in both. In LIVE's own trades UNG lost −$6.1k static / −$12.8k full, USO −$3.5k / −$2.9k; c1's XLE trips made +$0.6k / +$2.5k.
Variants (nudge proxies): no-UNG-only + XLE full 15,102% (ok), + DBC exclusion 12,674% (just below LIVE).
**Why it fails:** walk-forward on the primary setup. In-sample 2020-03..2023-03, full universe, LIVE's CAGR/MDD score beats c1 on **0/21**
capitals and 0/4 IS start dates (2.14 vs 1.97 at $5k; IS return 862% vs 825%, MDD 52.7 vs 55.8): W1 (2020–21, the oil rebound that USO
caught) costs 45 points. On static the IS is the other way round (21/21 for c1, 1.53 vs 1.21). So the gain is real on the honest static
universe and on every path after 2023, but the primary-setup in-sample period would not have chosen it. Not shipped (fails bar item 1).
**Mechanism:** as m2 (roll decay of front-month futures ETFs in contango, documented since 2009) plus an equity ETF that keeps energy-cycle
exposure without the roll.

**Meta-finding (confirms 11/28).** Under big-bet, every signal/timing tweak (8 of them this week) loses most windows and 1–9/20 jackknife
universes; the only lever that survives the jackknife, capital sweep and start-date checks is the universe (what can be held). Signal tweaks
that cut drawdown (a1 tq_accel static MDD 41.6 vs 57.6, b2 46.1) cost the A+ trades on the full universe.

**Top 3:** 1) **c1 XLE instead of USO/UNG** — passes windows, jackknife, static, capital sweep, start dates; fails walk-forward on the full
universe only (IS 2020-03..2023-03). Needs the user's call (it would sell USO, ~50% of growth, at the next scan) or a shadow log. 2) m2 no
USO/UNG (11/28) — same WF failure, weaker windows (2/4 full) and jackknife (16/20). 3) a3 frog-in-the-pan gate — 3/4 windows, static ok,
lower MDD on both universes, but jackknife 4/20 and nudges fail: needs a broader universe to judge, not shippable.

### 2026-12-10 (user-requested) — "How to read a stock" cheat sheet (price, candles, EMA 20/50, volume, market cap, P/E, 52-week, yield)

The bot already trades on daily OHLC bars (fills at the open) with a smoother trend measure (trend quality); the post's other rules were
mostly tested before: volume ratio ✗, 52-week high ✗✗, moving-average stacks ✗. New here: EMA 20/50 (`exp_1210.py` -> `data/exp_1210.txt`,
harness `ma_stack='e2050'` / `stack_exit='e2050'`, current big-bet LIVE, $5k from 2020). Entry gate close>EMA20>EMA50: static +542% vs +658%,
full +5,346% vs +12,969%. Exit on EMA20<EMA50: static +742% (orders 783 vs 175), full +5,266%. Both: +407% / +3,164%. Helps one universe or
neither, hurts the full one in every start: not adopted. P/E / fundamentals stay untestable without point-in-time data (backlog #14). The
method is applied as a display instead: the new Stock analysis tab reads any US/SG/HK/AU stock in the post's nine steps.

### 2026-12-10 (user-requested) — our own 12-month forecast, no analysts

Why: Yahoo answers HTTP 429 to Render at the crumb step (cookie OK; browser UA, retries and curl_cffi Chrome impersonation all
refused), so analyst targets never reach the live site. `own_forecast_check.py` -> `data/own_forecast_check.txt`: walk-forward, monthly,
21 US/SG/HK/AU stocks, full daily history, only data up to each date. Middle = median of the past 5 years' overlapping 12-month returns:
median abs error 15.8% vs 15.8% for "no change" (3-year lookback: 16.6% vs 16.2%) -> no skill at direction. Ranges (share of real
12-month outcomes inside): 10th-90th pct of past 12-month moves 68% (5y) / 56% (3y), too narrow; 5th-95th pct 75%; volatility band
(+-1.28 sigma, no drift) 74%. Shipped the 5th-95th band as "Our 12-month estimate" on the Stock analysis tab, shown only when analyst
targets are unavailable, labelled as a 3-in-4 range whose middle is no better than no change.

### 2026-12-10 (user-requested) — reel: "focus on clean charts that surf the 9 / 21-day moving averages"

The idea: trade only stocks whose price rides its 9- and 21-day averages (short when a bounce fails at them, buy when a dip holds),
skip choppy ones. "Clean trend" is what live growth already ranks by (trend quality = 126d slope x R^2), so the testable new parts were
MA timing. `exp_1210b.py` (harness `pullback_max`, `stack_exit='e21'/'e9'`, big-bet LIVE, $5k, to 2026-11-20): selling on a close below
EMA21 / EMA9 -> orders x12-15, full +2,049% / +1,382% vs +12,969%, negative from some starts ✗✗. Buying only when the close is within
2% / 5% / 10% of EMA21: static +1,056% / +694% / +722% vs +658%, full +14,680% / +16,935% / +13,772% vs +12,969% (promising). Ship bar
(`exp_1210c.py`, centre 2%, grid 1-3%): windows 1/4 (W1-W3 -40 / -41 / -56 pts, W4 +591), jackknife 10/20 FAIL; static 1,202% vs 755%,
nudges and walk-forward ok. The gain is all in 2024-26: not shipped. Shorting clean downtrends is not modelled by the harness.

### 2026-12-12 (weekly routine, run 12/13) — 10 new ideas vs big-bet LIVE, none pass; "held satellites must keep 55% confidence" (d1) is the new top candidate

Scripts: `exp_1212_review.py` (benchmarks + counterfactual), `exp_1212.py` (10 ideas + c1 re-check), `exp_1212b.py` (trying to break d1)
-> `data/exp_1212*.txt`. New harness features, all off by default (LIVE to 12/12: full +12,078% / MDD 62.3, static +589% / MDD 57.6):
`held_conf_min`, `r2_pow`, `earn_trim`, `decay_exit`, `fast_dd`, score_mode `tq_rel`.

**Health: OK.** Decisions logged every weekday 12/07–12/11 (3 scans/day; 2 recorded on 12/11). 0 growth fills: by design, every scan
held CRM + USO (top-2 trend quality among names past the gate; MSFT shortlisted at 63–70%, META ranked below on trend quality). No 0-byte
state files. Halt off by design (no drawdown reasons). Pytest 847 passed. The ledger was rebuilt from Tiger's real fills on 12/05 (9c3ad699,
outside this routine): growth cash_reserve is now −$74.85 (fully invested). Ledger $3,427.91 (12/11) vs Tiger CRM 10 × $164.95 + USO 14 ×
$129.30 − $74.85 = $3,384.84 at Tiger's weekend marks: OK. **Event guard:** `event_flags.json` last refreshed 12/09 (AMD / META 8-K item
5.02, not blocking); 12/10 and 12/11 left it unchanged, which is the module's designed fallback when the SEC ticker directory can't be fetched
(the previous flags are kept). No wrong blocks. Not an ops fault for trading; worth a look in the Render logs if it persists.

**Review (12/04 close → 12/11 close).**

| | Week | Since start |
|---|---|---|
| Growth (rebuilt ledger) | **−6.5%** ($3,667.57 → $3,427.91) | −31.4% (from $5,000 on 8/12) |
| Dividend (ledger, rebuilt 12/05) | −1.7% ($31,298.72 → $30,766.47) | +2.6% (from $30,000 on 8/15) |
| SPY | −3.1% | −8.7% (from 8/12) |
| QQQ | −2.1% | −11.5% |

- No trades: 0 closed trips, $0 commissions. All of the loss is from holding: CRM −8.7% (now −17% vs its $198.82 cost, 3% above its 20% stop at
  ~$159) and USO −7.0% (crude fell). XLE −6.5% too, so c1 would not have helped this week. META +9.9% was not held (trend quality 0.04).
- Why growth trails dividend by 34 pts since inception: two 50% bets with beta > 1 in a falling tape (SPY −8.7%, QQQ −11.5% since 8/12), 3
  stop-outs in late November, and CRM's earnings drop. Dividend holds 6 defensive names (ABBV/CVX/JEPI/KO/MO/SPYD) with ~15% cash.
- Counterfactual: the harness path from 11/20 holds the same CRM 10 / USO 14 (−7.8% to 12/11); live from the same date (rebuilt ledger
  $3,630) is −5.6%: no execution drift. The long 2020 harness path stopped out of CRM on 12/11 (its cost basis is higher) and holds META + USO.

**Shipped-change checks.** 1ae75acc big-bet: equity $3,428 vs the 60% drawdown trigger (~$2,054 from the $5,135 peak): 33% down, not hit.
1dc93d27 halt off: never halted. 1d78a173 event guard: no wrong blocks (refresh gap above). 039bc977 index core: dormant (core_pct=0).
1fd12930 trendq: next 4-week check 12/19. b67e50f0 / d47948f8: dormant (halt off).

**Tests vs current LIVE (big-bet, halt off), END 12/12.**

| Idea | Full | Static | Windows / jack / nudge / WF | Verdict |
|---|---|---|---|---|
| **d1 held satellite must keep confidence ≥ 50** | **15,378%** (63.0) | **651%** (54.6) | 2/4 (W1, W3 tie), **15/20**, nudge 40 ✗ (−490), **WF ok** | candidate, re-centred below |
| d2 confidence gate 65 | 8,843% | 386% | 0/4, 1/20 | ✗✗ |
| d3 gate new entries on trendq ≥ 0.05 instead of confidence | 7,294% | 575% (51.0) | 1/4, 3/20 | ✗✗ |
| d4 trendq with R²^0.5 | 7,933% | 586% | 1/4, 6/20 | ✗ |
| d5 sector tilt weight 0.2 | 10,182% | 528% | 1/4, 7/20, WF picks LIVE | ✗ |
| d6 halve a held satellite 1 session before earnings | 8,457% | 517% | 0/4, 2/20, orders +29% | ✗✗ (as 11/01 predicted) |
| d7 drop a satellite once trendq < 50% of its entry trendq | 10,230% (65.8) | 654% | 0/4, 4/20 | ✗ |
| d8 trend window 100d | 5,821% | 426% | 2/4, 7/20 | ✗✗ |
| d9 trendq on 63d while QQQ is >10% off its 126d high | 4,657% (72.0) | 325% | 0/4, 3/20 | ✗✗ |
| d10 trendq of price / SPY (relative-strength trend) | 9,130% | 725% | 1/4, 11/20 | ✗ |
| c1 re-check (XLE in, USO/UNG out) | 16,013% | 917% (52.1) | 3/4, 16/20, WF ✗ (IS picks LIVE) | unchanged: fails WF only |

**Trying to break d1** (`exp_1212b.py`). Threshold sweep (full / static return): 30 → 12,180 / 589 (= LIVE, never binds); 40 → 11,588 / 551;
44 → 13,385 / 660; 48 → 15,476 / 671; 50 → 15,378 / 651; 55 → 13,753 / 785; 60 → 14,008 / 811; 66 → 16,137 / 1,120; 70 → 16,205 / 1,099
(MDD 41.9 static, but orders 419 vs 276). Every threshold from 44 up beats LIVE on BOTH universes, static MDD falls as it rises. Paired
capital sweep $4.0–6.0k: **22/22 paths on both universes** at 50 and at 60; start dates 2020/21/22/23: **4/4 on both** (static 2022 start
+73% / +106% vs +43%). Ship bar re-centred: **55** → windows 2/4 (W1 tie, W2 +16, W3 −23, W4 +73), jack 13/20, static 785% vs 589%,
nudges 44/66 +1,307 / +4,059, WF ok (IS picks 66, OOS 1,187% vs 1,138%) → **fails only the windows check**. 60 → windows 1/4, jack 9/20.
**Mechanism:** held names skip the 70% entry gate entirely, so a satellite whose composite score has decayed (momentum gone, sector
out of favour) keeps a 50% slot until the 20% stop, while names that would pass the gate wait. A softer hold-gate retires decayed bets
before the stop. Today's book (confidence ≈ CRM 62, USO 60 from the logged scores) would not change at 55.
Not shipped: fails bar item 2 (needs 3 of 4 windows beaten; W1 never binds, W3 loses 23 pts).

**Top 3:** 1) **d1 hold-gate at 55%** — passes WF, jackknife, static, nudges, 22/22 capitals and 4/4 starts on both universes; fails only the
windows count (W1 a tie, W3 −23 pts). Needs the user's call, or a shadow log. 2) **c1 XLE instead of USO/UNG** — unchanged: fails WF only.
3) d10 relative-strength trendq — static 725% vs 589% but jackknife 11/20 and nudges fail: weak.

### 2026-12-20 (user-requested) — reel "Options explained by an $80M trader" (Decoded Genius): is it true?

`options_claims_check.py` -> `data/options_claims_check.txt`. Black-Scholes model on 14 US names with 15-37 years of daily history (no option
price history exists here, so a model, not a record), buying a 30-day at-the-money call every month and holding to expiry. Results at
implied vol = 1.15 x realised (the long-run gap; 1.00 is generous to the buyer): 40% of trades expired worthless, 51% lost more than half the
premium, 23% made 2x or more, 6% made 4x or more, median trade -54% (k=1.00: -47%). Putting ALL money into calls each month ended near zero for
14 of 14 names; 10% of money in calls beat owning the stock only if options were priced at exactly realised vol (k=1.00, and on stocks that
mostly rose a lot: survivorship), and lost badly at k=1.15 (median $29k vs $824k from $10k). The reel's claims: ~10x leverage (really 14-54x
for a 30-day ATM call), "lose all if it falls 5%" (an instant 5% drop costs 36-86% of the premium; 100% only at expiry), "stock +10-20% ->
option +100-200%" (true or higher), worst case = the premium (true for buyers). Omits time decay, breakeven (1.8-7% for a 30-day ATM call) and
position size. The $20K -> $80M claim is unverifiable. Not an input to the bot (the bot trades shares only).

### 2026-12-25 (user-requested) — rule-built satellite list (#11/#60), 1-semi cap, no commodity funds: none pass

`pit_data.py` (point-in-time S&P 500 membership from Wikipedia + Yahoo daily bars; 575 names with data, 73 of 656 ever-members missing,
mostly delisted -> some survivorship left), `exp_1225_universe.py` -> `data/exp_1225.txt`. LIVE on this data 12,643% / MDD 62 (matches the
Tiger-data 12,517%). Ship bar vs LIVE big-bet:
| candidate | full | windows | jackknife | static guard | walk-forward |
| no commodity funds (6) | 12,857% | 2/4 | 19/20 | ok (1,419 vs 628) | FAIL |
| no USO/UNG | 13,745% | 2/4 | 15/20 | ok (1,056 vs 628) | FAIL |
| max 1 semi | 3,263% (MDD 72) | 0/4 | 1/20 | FAIL (473 vs 628) | FAIL |
| no commodity + max 1 semi | 4,208% | 0/4 | 4/20 | ok | FAIL |
| rule top-30 traded (N=20/50: 1,271 / 1,502%) | 837% (MDD 55) | 0/4 | 4/20 | ok (837 vs 628) | FAIL |
| rule top-30 + max 1 semi | 952% | 0/4 | 4/20 | ok | FAIL |
Calendar 2025 / 2026 / since 8/12: LIVE +42 / +94 / -26; rule +37 / +31 / -18; SPY +17 / +8 / -4. Post-hoc (`exp_1225b.py`, informs only):
rule list vs the old hand-picked "static" list under the same rules: full 837-1,502% vs 628%, from 2023-03 524-1,084% vs 119%, but
windows 2/4 at every N and jackknife 11-14/20. Reading: the full-list headline is mostly hindsight (a rule that only knew the past earns
~1/15 of it); semi caps hurt on every list; nothing shipped. Holdings the rule-30 list would have on 12/24: LLY, PLTR (live: AAPL, USO).

### 2026-12-26 (weekly routine, run 12/28; also covers the unfinished 12/19 run) — 9 new ideas vs big-bet LIVE, none pass; the hold-gate (d1) is downgraded, c1 is top again

Scripts: `exp_1226_review.py`, `exp_1226.py` (runs the idea list in `exp_1219.py`), `exp_1226b.py` (trying to break e7), `exp_1226c.py` (rollback
check), `exp_1226d.py` (hold-gate on the point-in-time rule list) -> `data/exp_1226*.txt`. **The 12/19 run stopped before its ideas were evaluated
or anything was recorded**: `data/exp_1219.txt` holds only the two LIVE lines; its review and trend-quality checks are complete. New
`fast_eval.py`: the same `shipbar.evaluate` verdicts, but each unique simulation runs once across all cores (11 ideas in ~80 s). New harness
features, all off by default: `swap_confirm`, `rot_days`, `abs_mom_gate`, `tq_score_w`, `riskoff_win`, score_modes `tq_plus`, `tq_mom_rank`.

**Health: OK.** Decisions logged every weekday 12/14–12/28. No 0-byte state files. Halt off by design. Ledger $3,570 (12/28) vs Tiger AAPL 5 + USO 14 −
$90.47 = $3,556: OK. Event guard refreshed 12/24 and 12/25, no wrong blocks. Pytest: 1 failure, a calendar bug in a TEST
(`test_weekly_gain_chart_data_computes_pct_gain_from_monday` failed every Monday; the dashboard code is right). Fixed by pinning its date.

**Ops fault found and fixed: swaps could be blocked by the capital cap.** `reconcile_positions` lists buys before full exits, and the risk check runs in that
order, so in a swap the new 50% name was counted ON TOP of the holding it replaces (150% of equity vs the $5,000 cap). Any full swap is blocked once equity
passes ~$3,333 (it is $3,570 now): the old name is sold, the new one rejected, and half the book waits in cash for the next scan. Seen on 12/16: MSFT rejected ("would push capital
at risk to $5083.58") in both pre-open scans; the 9:35 scan passed only because a lower price cut the order from 4 shares to 3. No loss so far. The harness has always sold
first, so this was live drift. Fix: `PortfolioProfile.exits_before_buys` (growth only) checks and places exits first, only when all orders are in one market. The
cap is unchanged; dividend is unchanged. 5 new tests; full suite 861 pass.

**Review (closes; dividend = its ledger's scan-time marks).**

| | 12/11 → 12/18 | 12/18 → 12/24 | Since start |
|---|---|---|---|
| Growth | +2.4% ($3,428 → $3,511) | **+0.9%** (→ $3,542) | −29.2% (from $5,000 on 8/12) |
| Dividend | −1.6% | +2.6% ($30,267 → $31,064) | +3.5% (from $30,000 on 8/15) |
| SPY | +3.1% | +1.8% | −4.2% (from 8/12) |
| QQQ | +5.8% | +0.4% | −5.9% |

- Trades (all 12/16–12/18, none since): CRM sold −$417.44 (stop-loss, −20.9%), MSFT bought 12/16 and sold 12/18 +$55.55, AAPL bought 12/18.
  2 closed, 1 win, 4 orders, $11.94 commissions. Unrealized 12/28: AAPL +$90, USO +$11. No stop-out re-entries. Book: one tech name + one oil futures ETF.
- Growth trailed dividend this week because USO (half the book) fell 0.4% while AAPL rose 2.3%. Since August the gap is the two-bet concentration and CRM.
- Counterfactual: harness LIVE from 12/14 +3.6% vs live +3.3%, same AAPL + USO book; no execution drift.

**Shipped-change checks.** 1fd12930 trend quality (4-week re-check, `exp_1226c.py`, each config on the dates it was live): 10/26 → 12/24 live −20.3%, harness
trendq −22.6%, momentum −19.8%. Live trails the revert target by ~0.5–0.8 pts vs the 3-pt trigger: **not hit, keep**. But momentum has led by 7.5 pts since
11/24 (it held MSFT/CRM instead of USO). (Live is measured on the rebuilt ledger, $4,460 at 10/23; the older $4,634 figure predates the rebuild
and must not be mixed in.) Long-run, momentum ranking loses 0/20 jackknife (`exp_1219_trendq_check.txt`). 1ae75acc big-bet: 31% below the peak vs the 60% trigger.
1dc93d27: never halted. 039bc977 index core: dormant, review moot. Shadow test: rule list built (2026Q4), first record due after tonight's open; nothing to compare yet.

**Tests vs current LIVE (full 12,633% / MDD 62.3, static 627% / MDD 57.6), bars to 12/24.**

| Idea | Full | Static | Windows / jack / nudge / WF | Verdict |
|---|---|---|---|---|
| e1 swap only after 2 scans out of the targets | 9,077% | 553% | 0/4, 6/20 | ✗✗ |
| e2 rotate on Mondays only | 12,835% | 376% | 2/4, 11/20, WF ✗ | ✗ |
| e3 rank = mean of trendq and momentum ranks | 7,596% | 668% | 1/4, 10/20 | ✗ |
| e4 new names need a positive 252d return | 12,388% | 480% | 0/4, 10/20 | ✗ |
| e5 trendq + 0.3 × composite score | 11,784% | 662% | 2/4, 13/20, nudge ✗, WF ✗ | ✗ |
| e6 252d trend window below QQQ's 200d SMA | 9,030% | 469% | 1/4, 11/20 | ✗ |
| e8 10% cash buffer | 8,949% (57.7) | 488% (53.9) | 1/4, 2/20 | ✗✗ |
| e11 rotate at the turn of the month only | 4,386% (70.9) | 533% (46.9) | 1/4, 1/20 | ✗✗ |
| **e7 = d1 + c1** | 15,271% | **1,373% (43.9)** | 2/4, 16/20, nudge ok, WF ✗ | candidate, see below |
| d1 re-check (hold-gate 55) | 14,356% | 823% (54.2) | 2/4, 13/20, nudge ok, WF ok | fails windows, see below |
| c1 re-check (XLE for USO/UNG) | 16,737% | 973% (52.1) | 3/4, 16/20, WF ✗ | fails WF only |

**Trying to break e7.** Capitals $4.0–6.0k: 21/21 vs LIVE on both universes; 5/5 start dates on both; other jackknife seeds 13/14/13. But the in-sample period
prefers LIVE on 21/21 capitals (same as c1), and against c1 ALONE the hold-gate adds nothing on the full universe (0/21 capitals; jackknife 6/12/10 of 20). Its
extra gain is only on the static list.
**Hold-gate on the rule list** (point-in-time top-traded S&P members, the least hindsight): 20 names 1,271 → 1,307%, 30 names 837 → 853%, 50 names 1,502 → 1,343%;
windows −6/−2/0/+4 pts; jackknife **5/20**. So d1 does not generalise beyond our hand-picked lists. **Downgraded**: do not switch it on.
Multiple-testing note: ~100 configurations have now been tried on this one price history, so a single good number means little; prefer ideas that also hold on the rule list.

**Top 3:** 1) **c1 XLE instead of USO/UNG**: passes everything except walk-forward (2020–23 favoured USO). It would sell USO, ~54% of growth. Needs the user's call
or shadow evidence. 2) **e7 = c1 + hold-gate**: best static result, but the hold-gate half fails on the rule list; needs live evidence. 3) **e5 trendq + 0.3 × score**: jackknife
13/20 and static ok, but nudges and walk-forward fail: weak.

### 2027-01-02 (weekly routine) — 12 new ideas vs big-bet LIVE, none pass; the jackknife never contained XLE (fixed), and c1 (XLE for USO/UNG) is now much stronger

Scripts: `exp_0102_review.py`, `exp_0102.py` (`bar` = ship bar, `rule` = the same settings on the point-in-time rule list), `exp_0102b.py` (c1 on the rule
list, extra jackknife seeds, calendar years) -> `data/exp_0102*.txt`. New harness features, all off by default: score_modes `tq_wins`, `tq_on`, `tq_ew`,
`tq_vw`, `tq_ens`, `tq_hi`, `tq_seas`, `tq_down`, and `tilt_grp`. LIVE to 12/26 reproduces the last log exactly (12,633% / 62.3; 627% / 57.6).

**Test-rig fault found and fixed.** `shipbar.jack_pairs` kept `int(1 x 0.7) = 0` of a single added symbol, so XLE was in **0 of 20** jackknife universes. Every
jackknife count logged for `+xle` before today (c1 16/20, e7 16/20, the c1 / e7 seed checks of 12/05 and 12/26) really measured "no USO/UNG" alone. Now the added symbol is
always present. Other ideas are unaffected (they add no symbols; sets of 2+ added symbols were sampled, not dropped). Price files are also read once per process now.

**Health: OK.** Decisions logged on all 4 trading days 12/28–12/31 (1/1 was a holiday), 3 scans on most days. 0 growth orders by design: every scan held AAPL + USO. No 0-byte files.
No drawdown, event-guard or capital-cap rejects. Ledger $3,507 (12/31) vs Tiger AAPL 5 + USO 14 − $90.47 = $3,503: OK. Event flags refreshed 12/31, no events. Pytest 861 passed.

**Review (12/24 → 12/31 closes; dividend = its ledger's scan-time marks).**

| | Week | Since start |
|---|---|---|
| Growth | **−1.1%** ($3,542 → $3,504) | −29.9% (from $5,000 on 8/12) |
| Dividend | −0.4% ($31,064 → $30,954) | +3.2% (from $30,000 on 8/15) |
| SPY | −2.3% | −6.4% (from 8/12) |
| QQQ | −2.7% | −8.5% |

- 0 trades, $0 commissions, no stop-outs. AAPL −2.4%, USO +0.2%: the oil half kept growth ahead of SPY. XLE did +1.1%. Unrealized at Tiger's marks: AAPL +$43, USO +$5.
- Dividend fell less because it is defensive and spread over 7 names; since August the gap is still the two-bet concentration plus the CRM and November stop-outs.
- META was shortlisted at 69.1% confidence vs the 70% gate on 12/30–12/31; its trend quality is low, so it would not have displaced AAPL or USO.
- Counterfactual: harness LIVE from 12/14 +2.5% vs live +2.2%, same two names: no execution drift.

**Shipped-change checks.** 1ae75acc big-bet: 31.8% below the peak vs the 60% trigger. 1dc93d27: never halted. 1fd12930 trend quality: no new 4-week check due (next ~1/23), but fresh from 11/20
momentum ranking is at +1.4% vs −4.1% for trendq (live −3.5%): keep watching. Exits-before-buys: no swap yet, not exercised. 039bc977: dormant. Shadow test: started 12/28; 4 sessions in, the rule list
(MRNA + V) is $3,677 (+4.0%) vs live $3,509 (−0.9%): far too early to read.

**Tests vs LIVE (full 12,491% / MDD 62.3, static 620% / 57.6), bars to 12/31.** Rule list = top 30 traded, LIVE rules there 837% / MDD 55.

| Idea | Full | Static | Windows / jack / nudge / WF | Rule list (jack) | Verdict |
|---|---|---|---|---|---|
| g1 clip daily moves at 2 sd before measuring the trend | 6,038% | **1,036%** (52.0) | 2/4, 6/20, ✗, ✗ | 775% (14/20) | ✗, the most interesting of the signals |
| g2 overnight-only trend | 601% | 263% | 1/4, 0/20, ✗, ✗ | 198% (1/20) | ✗✗ |
| g3 exponentially weighted trend (63d half-life) | 7,878% | 596% (50.7) | 1/4, 4/20, ✗, ✗ | 327% (2/20) | ✗✗ |
| g4 volume-weighted trend | 2,390% | 553% | 1/4, 1/20, ✗, ✗ | 478% (12/20) | ✗ |
| g5 average of 101/126/151d trends | 6,199% | 785% | 2/4, 7/20, ✗, ✗ | 579% (3/20) | ✗ |
| g6 trendq x closeness to the 52-week high | 3,536% | 447% | 0/4, 2/20, ✗, ✗ | 633% (13/20) | ✗✗ |
| g7 trendq + same-season return | 6,840% | 555% | 1/4, 7/20, ✗, ✗ | 534% (7/20) | ✗ |
| g8 slope / downside deviation | 760% | 166% | 0/4, 0/20, ✗, ✗ | 916% (13/20) | ✗✗ |
| g9 tilt by industry group instead of sector | 10,131% | 550% | 2/4, 5/20, ✗, ✗ | not run | ✗ |
| g10 size the two bets by inverse volatility | 3,556% | 345% | 0/4, 0/20, –, ✗ | 572% (2/20) | ✗✗ |
| g11 add XLE, keep USO/UNG | 12,264% | 450% | 1/4, 11/20, –, ✗ | 904% (16/20) | ✗ |
| g12 add XLE, drop UNG only | 14,755% | 721% (52.0) | 1/4, 16/20, –, ✗ | not run | ✗ (subset of c1) |
| **c1 XLE instead of USO/UNG** | **16,370%** | **950%** (52.1) | **3/4, 18/20 (corrected), –, ✗** | see below | fails WF only |

**c1 on the rule list** (the real question: same point-in-time stocks, which energy vehicle?). Full-period return with USO+UNG / neither / XLE: top 20 names 852 / 1,271 / **1,361%**, top 30 658 / 837 / **904%**,
top 50 1,131 / 1,502 / **1,506%**. Jackknife (top 30): XLE beats USO+UNG **20/20**, neither beats USO+UNG **20/20**, XLE beats neither 16/20. Windows vs USO+UNG: 3/4 at every list size, and the loser is always W1
(2020-21). Own list, 4 more seeds with XLE really in: **20, 19, 20, 20** of 20 (without XLE: 14–17).
**What still argues against it.** The edge is lumpy: by calendar year (fresh start each January, 5 capitals) c1 is clearly ahead in 2023 (+189% vs +157%) and 2025 (+91% vs +44%), tied in 2020 and 2024, and BEHIND in
2021 (+167 vs +185), 2022 (−37 vs −34) and 2026 (+82 vs +93). Walk-forward still picks LIVE on 2020–23. So it was not shipped. Mechanism (futures roll cost in USO/UNG) is known and not mined from these results, though the idea itself came from seeing LIVE's USO/UNG losses.

Multiple-testing note: ~113 configurations tried on this one history so far.

**Top 3:** 1) **c1 XLE for USO/UNG**: fails walk-forward only; needs the user's yes (it would sell USO, over half of growth, and buy the next-ranked name) or a second shadow book (#79). 2) **e7 = c1 + hold-gate**: unchanged,
the hold-gate half fails on the rule list; its jackknife needs a re-run with the fixed rig. 3) **g1 clipped-move trend**: helps on static (1,036% vs 620%) and 14/20 on the rule list, but halves the full list and its
nudges fail: needs a reason the full list disagrees.

# Evaluation Protocol

**Project:** QUOTE — Round 1 Evaluation Protocol (`v1.0.0`)  
**Status:** Phase 0 Normative Protocol (evaluation runs pending Phase 1)  
**Source Authority:** `REQ-0001-phase0-kickoff` (`APPROVED`)

## 1. Primary Metric

- **Metric:** Mean net terminal PnL (`C_final - C0`) in integer monetary subunits across independent held-out sessions.
- **Comparison method:** **Paired differences** on identical exogenous scenario seeds, reported with a **paired 95% confidence interval**.
- **Important note:** Positive profitability or statistical outperformance of the primary agent is **not** a Phase 1 implementation acceptance requirement. Honest, reproducible reporting of all runs (including failures) is required.

## 2. Secondary Diagnostics

| Diagnostic | Purpose |
| --- | --- |
| Median net terminal PnL | Detect skew or outlier-driven means |
| Lower-tail outcomes | Worst-case / tail-risk exposure across seeds |
| Intraday drawdown | Peak-to-trough marked equity loss within sessions |
| Inventory exposure | Time-weighted and peak absolute inventory relative to `L` |
| RFQ participation rate | Fraction of RFQs quoted and filled (detects abstention regimes) |
| Conditional win rate | Win fraction conditional on submitting an eligible quote |
| Exchange hedge costs | Explicit spread and fee costs incurred from hedging IOC orders |
| Terminal settlement costs | Explicit `|I| * (h_terminal * V + f_terminal)` penalty separated from pre-settlement PnL |

## 3. Frozen Seed Manifests

| Split | Minimum Size | Purpose | Tuning Allowed |
| --- | --- | --- | --- |
| `dev` | Scripted + dev seeds | Fixture checks, debugging, unit tests | Yes |
| `val` | Frozen validation manifest | Strategy ablation and parameter screening | Logged per experiment |
| `held_out` | **≥ 200 independent seeds** | Final confirmatory paired evaluation | **No** |

Every manifest records `manifest_id`, seed list, configuration hash, strategy version IDs, Python interpreter build, and pinned dependency lock hash.

## 4. Abstaining Control & Fairness Controls

- **Abstaining control:** Every evaluation includes an agent that declines all RFQs and submits no exchange orders (`Net PnL = 0`). If abstention dominates across reasonable settings, flag simulator degeneracy.
- **Fixed opponent pools:** Freeze competing baselines (at least two distinct fixed-spread agents) during primary comparisons.
- **Permutation check:** Verify that permuting agent registration order preserves outcomes for fixed canonical IDs.

## 5. Sensitivity Suite

Run frozen strategies across:
1. **Exchange cost / liquidity grid:** At least **3** distinct exchange fee or displayed-depth settings.
2. **Terminal penalty grid:** At least **3** distinct terminal penalty settings (including `h_terminal = 0, f_terminal = 0`).

Report ranking changes and RFQ participation rates for every setting, explicitly highlighting any regime where abstention dominates.

## 6. Acceptance Criteria Checklist

### Phase 0 (Specification & Design)
- [ ] Versioned Round 1 specification with no unresolved economic behavior (`ROUND_01.md`)
- [ ] Nine-round planning matrix submitted for separate scientific review (provisional later rounds marked)
- [ ] Complete reference configuration documented
- [ ] Machine-readable event/action contract with valid/invalid examples
- [ ] ≥ 15 independently hand-calculated scenario fixtures (`ACCOUNTING_SPEC.md` provides 16)
- [ ] Frozen dev/val/held-out seed sets & versioned experiment protocol
- [ ] Primary metric (mean net terminal PnL + paired 95% CI) and secondary diagnostics specified
- [ ] Decision log covering Python environment, DES architecture, settlement, provenance, excluded features
- [ ] Written causality and accounting walkthrough verifying no look-ahead and hard position limit `L`

### Phase 1 (Implementation & Verification)
- [ ] Complete Round 1 competition: 1 instrument, ≥ 2 fixed-spread baselines, 1 primary agent, abstaining control
- [ ] Pass all Phase 0 fixtures with exact integer equality and zero ledger discrepancies
- [ ] ≥ 100 randomized deterministic sessions and ≥ 10,000 order/quote/cancel/fill transitions with zero violations
- [ ] Identical canonical event-stream hashes, fills, balances, and scores across 3 repeated runs (excluding wall-clock metadata)
- [ ] Ledger-only replay reconstructs balances and leaderboard without invoking strategies
- [ ] Prefix causality test passes (future changes beyond cutoff leave earlier observations/decisions identical)
- [ ] Strategy-independence test passes (changing/disabling one strategy leaves exogenous streams unchanged)
- [ ] Deadline boundary tests pass (`D-1` eligible; `D`, `D+1` rejected) and registration-permutation tie invariance passes
- [ ] ≥ 10,000 independent two-way equal-price ties yield win fraction in `[0.48, 0.52]`; multiway ties & depth contention tested
- [ ] Simultaneous opposing commitments cannot bypass `L`; rejected replace preserves reservation; in-transit cancel does not release capacity
- [ ] Finite depth, partial IOC fills, expired residuals, arrival-time marketability, and non-privileged hedging verified
- [ ] Long, short, and flat terminal cases yield `I = 0`, zero reservations, and exact cash reconciliation
- [ ] React terminal runs on real session & replay; reconnect recovery lossless; disabling UI preserves canonical hashes
- [ ] Held-out evaluation across ≥ 200 independent seeds with paired 95% CIs; all runs reported
- [ ] Sensitivity suite run across ≥ 3 cost/liquidity and ≥ 3 terminal-penalty settings
- [ ] Environment metadata, config hash, seed manifest, throughput, and peak memory recorded
- [ ] No live trading connectivity, paid APIs, ML/RL components, or remote GitHub pushes

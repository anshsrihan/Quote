# Bias Control Specification

**Project:** QUOTE  
**Status:** Phase 0 Normative Controls (implementation pending Phase 1)  
**Source Authority:** `REQ-0001-phase0-kickoff` (`APPROVED`)

This document defines mandatory controls against methodological, causal, execution, and fairness biases. Every Phase 1 component and evaluation run must satisfy these controls.

## 1. Look-Ahead Bias (`event_ts` vs `available_ts`)

- **Dual timestamps:** Every externally observable event carries:
  - `event_ts`: nonnegative integer microsecond when the event occurred at the source.
  - `available_ts`: earliest simulated microsecond when the event may be delivered to the specified recipient (`available_ts >= event_ts`).
- **Delivery gate:** An agent invoked at decision time `d` receives **only** events with `available_ts <= d` that are permitted by its information entitlement.
- **Strict isolation:** Separate authoritative venue state from delayed participant views. Never expose future events, hidden client reservation prices, competitor submissions, latent prices, engine PRNG state, or undisclosed fills.
- **Immutable snapshots:** Batch simultaneous observations and deliver immutable, recipient-specific snapshots before processing any resulting action.
- **Prefix causality test:** Modifying exogenous events strictly after a cutoff timestamp must leave all observations and decisions through the cutoff identical.

## 2. Hindsight Bias

- **Pre-registration:** Round rules, reference configuration, seed manifests, and evaluation metrics are frozen before strategy tuning begins.
- **Rule stability:** Settlement conventions, fee schedules, and tie-breaking rules cannot be changed retroactively after viewing strategy results to favor a particular policy.
- **Complete reporting:** All registered runs—including losing runs, degenerate incentives, and aborted experiments—must be retained and reported.

## 3. Simulator and Researcher Bias

- **Explicit assumptions:** Round 1 uses synthetic independent price increments, independent RFQ arrivals, fixed reservation distribution (`R ∈ {1, 2, 3, 4}`), predictable top-of-book replenishment, and zero market impact. These are disclosed synthetic defaults, not empirical facts.
- **Abstaining control:** Every evaluation includes an abstaining agent to detect simulator regimes where declining all RFQs dominates trading.
- **Sensitivity suite:** Strategy rankings must be tested across multiple exchange-cost/liquidity regimes and multiple terminal-penalty settings (including zero penalty) before drawing robustness conclusions.
- **Provenance honesty:** Unverified historical competition claims are never embedded as hidden simulator assumptions.

## 4. Selection and Survivorship Bias

- **Frozen seed sets:** Development, validation, and held-out seeds are generated and version-locked prior to tuning.
- **Paired comparisons:** Competing strategies run on identical exogenous scenario seeds to eliminate lucky/unlucky seed selection.
- **No cherry-picking:** Individual cherry-picked trajectories cannot substitute for aggregate metrics across the full held-out manifest (≥ 200 seeds).

## 5. Execution Bias

- **No stale-book fills:** Exchange IOC orders execute strictly against authoritative venue state at arrival time (`d + configured_action_latency`), never against the participant's observed snapshot.
- **Finite liquidity:** Displayed depth is finite (initially 20 units per side) and replenished only at scheduled market updates. Unfilled IOC residuals expire immediately.
- **No instant/free hedging:** An agent can hedge an RFQ fill only after its private fill notification arrives and its resulting hedge order reaches the venue. No automatic free hedging, implicit price improvement, passive exchange orders, or participant crossing is permitted in Round 1.
- **Explicit costs:** Fees apply to executed quantities only and are recorded explicitly in the audit ledger.
- **Deadline precision:** RFQ deadlines `D` are exclusive (`deadline equality is late`).

## 6. Overfitting and Multiple Testing

- **Held-out firewall:** Held-out evaluation seeds are never used for parameter selection, bug-fixing heuristics, or spread tuning.
- **Registry tracking:** Every strategy variant evaluated on validation seeds is logged in the experiment registry so the effective number of trials remains visible.
- **Uncertainty reporting:** Primary metric comparisons report paired 95% confidence intervals rather than bare point estimates.

## 7. Competition Fairness

- **Equal information and latency:** By default, all competitors receive identical public event streams and equal deterministic action latency (`>= 1` microsecond).
- **Independent RNG domains:** Separate seeded randomness streams govern prices, RFQs, auction ties, exchange allocation, and each individual agent. Changing or disabling one strategy must leave exogenous price and RFQ streams unchanged.
- **Order-independent tie breaking:** Equal-price RFQ ties break uniformly via a reproducible draw keyed by `(scenario_seed, rfq_id, canonical_tied_participant_set)`. Simultaneous competing exchange orders allocate via a deterministic seeded uniform permutation independent of registration or callback order.
- **Identity rotation & fixed pools:** Freeze opponent pools and verify that permuting agent registration order preserves outcomes for fixed canonical IDs.

## 8. Hidden Evaluation and UI Isolation

- **Stream separation:** Maintain three distinct streams:
  1. Authoritative append-only audit stream (venue truth, includes hidden state for post-hoc verification).
  2. Information-filtered strategy stream (recipient-scoped, delivered at `available_ts`).
  3. Read-only UI projection (consumes projected events with sequence-based recovery).
- **No UI authority:** The React terminal must never compute authoritative prices, fills, PnL, or leaderboard rankings, and disabling the UI must leave canonical simulation hashes unchanged.
- **Canonical hashing:** Exclude wall-clock timestamps and runtime noise from canonical event-stream hashes used for reproducibility verification.

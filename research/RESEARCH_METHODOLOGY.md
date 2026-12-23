# Research Methodology

**Project:** QUOTE — Quantitative RFQ Market-Making Research Simulator  
**Status:** Phase 0 Normative Specification (no simulator implementation completed yet)  
**Source Authority:** `REQ-0001-phase0-kickoff` (`APPROVED`)

## 1. Research Charter

QUOTE is an independently specified, single-currency discrete-event research simulator for the reproducible comparison of market-making policies under controlled synthetic conditions.

- **Primary objective:** Measure and compare market-making policy behavior across frozen, deterministic scenarios with exact accounting, strict event causality, and fair multi-agent execution.
- **Provenance status:** `UNVERIFIED`. Public searches did not establish a primary rulebook matching the full nine-round, 300-asset, client-RFQ and exchange-trading description referenced during project inception. QUOTE is therefore governed as an independent research simulator rather than a historical competition replica.
- **Scope boundary:** Phase 0 specifies rules, schemas, fixtures, and evaluation methodology. Phase 1 implements one complete single-instrument competition (Round 1). Multi-asset coupling, learned policies, predictive signals, price impact, order-book queue models, and live trading connectivity are explicitly out of scope for Phase 1.

## 2. Pre-Registration of Hypotheses

Before running confirmatory evaluations or tuning primary strategies, each round must register:

1. **Mechanism under test** — the single principal research addition relative to the prior round (e.g., Round 1 isolates causal RFQ auctioning, finite exchange hedging, and terminal inventory penalty).
2. **Baseline policies** — frozen reference agents (Round 1 requires at least two distinct fixed-spread baselines plus an abstaining control).
3. **Primary hypothesis and null** — directional claim evaluated on the primary metric (mean net terminal PnL across independent sessions, paired 95% confidence interval).
4. **Falsification / failure condition** — explicit outcome that rejects the hypothesis or reveals simulator degeneracy (e.g., abstention dominates across reasonable cost settings).
5. **Seed manifests and stopping rule** — frozen development, validation, and held-out evaluation seed sets recorded before tuning.

## 3. Exploratory vs. Confirmatory Separation

| Phase | Purpose | Allowed Inputs | Strategy Tuning | Reporting Rule |
| --- | --- | --- | --- | --- |
| **Exploratory (Dev)** | Sanity checks, debugging, policy prototyping, fixture verification | Development seed set, scripted fixtures | Permitted | Clearly labeled exploratory; never cited as performance evidence |
| **Validation (Val)** | Hyperparameter selection, ablation checks, sensitivity screening | Validation seed set | Limited, logged per experiment | All tested variants recorded in the registry |
| **Confirmatory (Held-Out)** | Final comparative evaluation of frozen policies | Held-out seed set (≥ 200 independent seeds) | **Forbidden** | Report all runs, including failures, negative PnL, and nulls |

Once a held-out seed set is inspected for tuning decisions, it loses confirmatory status and must be replaced with a newly frozen held-out set for future confirmatory claims.

## 4. Experiment Registry Schema

Every registered experiment must record the following fields (machine-readable JSON/YAML preferred):

```yaml
experiment_id: string          # Unique immutable ID (e.g., EXP-0001)
status: string                 # DRAFT | REGISTERED | RUNNING | COMPLETED | ABORTED
phase: string                  # EXPLORATORY | VALIDATION | CONFIRMATORY
round_spec_version: string     # e.g., 1.0.0
config_hash: string            # Hash of frozen scenario configuration
seed_manifest_id: string       # Reference to frozen seed list
strategy_versions:             # Immutable version/commit identifiers per agent
  - agent_id: string
    version: string
    role: string               # PRIMARY | BASELINE | ABSTAINING_CONTROL
environment:
  python_version: string       # Exact interpreter build (Python 3.14 preferred)
  dependency_lock_hash: string # Hash of pinned, hashed dependencies
hypothesis: string
primary_metric: string         # mean_net_terminal_pnl_paired_95ci
secondary_metrics: [string]
canonical_run_hashes: [string] # Event-stream hashes excluding wall-clock metadata
outcome_summary: string        # Populated only after execution; null before run
```

## 5. Honest Conclusions Framework

Claims derived from QUOTE must explicitly identify their evidence tier and never overstate external validity:

| Evidence Tier | What It Establishes | Limitations |
| --- | --- | --- |
| **Mathematical** | Exact invariants (e.g., accounting conservation, increment variance = 0.5 ticks², risk-limit inequalities) | Proves internal consistency only, not realism |
| **Simulation** | Causal policy comparisons within QUOTE's explicit assumptions | Limited by synthetic flow, predictable depth refresh, fixed reservation distribution, zero impact |
| **Historical** | Calibration or comparison against verified historical data | **Not yet available** for QUOTE (`UNVERIFIED` provenance) |
| **Forward (Out-of-Sample)** | Performance on frozen held-out synthetic seeds unseen during tuning | Still constrained by the simulator's data-generating process |
| **Live** | Real-world execution quality, latency, impact, and profitability | Out of scope; Phase 1 has no live trading connectivity |

> Positive profitability or statistical outperformance in Phase 1 simulation is **not** an acceptance requirement; rigorous, reproducible, and honestly bounded evaluation is.

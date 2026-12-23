# Roadmap

> **Notice:** Only **Round 1** is approved as a normative specification (via `REQ-0001-phase0-kickoff`). **Rounds 2–9 are PROVISIONAL** planning entries and require separate scientific review and approval before implementation.

## Phase Boundaries

| Phase | Status | Included | Excluded |
| --- | --- | --- | --- |
| **Phase 0** | **APPROVED** | Research charter, provenance assessment, Round 1 normative rules, event/action schema contract, reference configuration, hand-calculated fixtures, seed-freeze protocol, decision log. | Simulator implementation, UI build, tuning. |
| **Phase 1** | **IN PROGRESS** | Single-instrument simulator, at least two fixed-spread baselines, one primary agent, abstaining control, finite exchange liquidity, deterministic replay, audit reconciliation, scoring, live React terminal, sensitivity runs. | Multi-asset coupling, learned policies, predictive signals, price impact, order-book queue models, advanced DP, live trading, paid APIs, remote pushes. |

Later phases introduce **one principal research mechanism at a time**, retain previous-round regression fixtures, and demonstrate incremental value through controlled ablations.

## Provisional 9-Round Planning Matrix

| Round | Status | Principal Mechanism | Research Hypothesis | Baseline | Key Observables | Hidden State | Primary / Key Metrics | Computational Note |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **1** | **APPROVED** | Single-instrument RFQ + finite exchange IOC + hard inventory limit + terminal penalty | Causal correctness, exact accounting, and inventory-aware quoting outperform naive fixed spreads without exploiting simulator artifacts. | Two distinct fixed-spread agents + abstaining control | Public mid/BBO, displayed depth, RFQ terms, private fills/outcomes | Client reservation price `R`, competitor quotes, engine RNG | Mean net terminal PnL (95% paired CI), participation, terminal & hedge costs | Lightweight discrete-event simulation; establish throughput/memory baseline |
| **2** | PROVISIONAL | Inventory-dependent skewing / reservation pricing | Explicit inventory skew reduces tail drawdown and terminal liquidation costs under higher arrival rates. | Round 1 best fixed-spread & primary agent | Same as R1 plus configurable arrival intensity | Same as R1 | Net PnL, lower-tail PnL, max inventory, terminal cost | Low; linear in event count |
| **3** | PROVISIONAL | Adverse selection / informative client flow | Detecting or pricing for post-RFQ price drift reduces negative markouts after fills. | Round 2 inventory-skew agent | Realized markout history, client RFQ flow | True drift / informed-vs-uninformed client type | Post-fill markout, conditional win rate, net PnL | Low-to-moderate; requires extra RNG streams |
| **4** | PROVISIONAL | Market impact & persistent liquidity depletion | Accounting for self-impact and slower replenishment prevents over-hedging losses. | Round 3 agent | Book depth changes, fill history | Latent liquidity recovery parameters | Hedge cost, slippage, net PnL | Moderate; stateful book dynamics |
| **5** | PROVISIONAL | Dynamic client reservation distributions / competition | Adapting quote shading to inferred competition improves profit per unit of risk. | Round 4 agent | Win/loss outcomes, public trade/close indicators | Competitor policies, shifting reservation distribution | RFQ win rate, spread capture, net PnL | Moderate; paired opponent-pool rotation required |
| **6** | PROVISIONAL | Latency & stale-quote risk | Explicit latency-aware shading reduces losses from adverse moves during quote lifetime. | Round 5 agent | Observed timestamps, configured latency profile | Concurrent in-flight market updates | Adverse fill rate, net PnL | Moderate; higher event queue density |
| **7** | PROVISIONAL | Multi-asset correlation (small basket) | Cross-asset hedging lowers portfolio variance compared to independent single-asset quoting. | Per-asset Round 6 agents | Correlated midprices and BBOs across basket | Latent factor loadings / regime shifts | Portfolio PnL, drawdown, factor exposure | Moderate-to-high; benchmark scaling before expanding |
| **8** | PROVISIONAL | Capital, margin & portfolio risk limits | Portfolio-aware allocation outperforms static per-asset limits under constrained capital. | Independent-limit Round 7 agent | Portfolio equity, margin utilization, per-asset depth | Stress-scenario correlation jumps | Return on capital, limit breach rate (0 required), tail loss | High; requires constraint-checking complexity profiling |
| **9** | PROVISIONAL | High-dimensional linked assets (up to 300) | Tractable approximations capture most of the hedging benefit where exact joint DP is infeasible. | Decoupled / heuristic factor-hedging baselines | Full multi-asset feeds, factor proxies | High-dimensional latent covariance/regime state | Net PnL, runtime latency, peak memory, approximation gap | **Very high:** exact joint DP may be infeasible; requires complexity analysis & benchmarks first |

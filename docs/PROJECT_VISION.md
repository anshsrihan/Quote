# Project Vision

## Scientific Goals

Project QUOTE exists to enable reproducible, controlled comparison of market-making policies in synthetic RFQ and exchange markets. The central scientific objective is to ensure that each stage of the simulator isolates a measurable increase in complexity while preserving comparable baselines, exact accounting, and strict causal integrity.

Before introducing sophisticated pricing, inference, or multi-asset models, Round 1 establishes a trustworthy foundation:

- Verifiable event causality with no look-ahead bias
- Exact integer accounting and counterparty reconciliation
- Hard, bypass-resistant inventory risk limits
- Fair, seed-deterministic auction tie-breaking and exchange allocation
- Deterministic replay and paired statistical evaluation across frozen seed sets

## Research Contribution

A common failure mode in trading simulators is rewarding exploitation of unrealistic execution assumptions—such as stale-book fills, infinite liquidity, instant post-fill hedging, missing fees, or floating-point rounding drift—rather than genuine market-making skill. Project QUOTE addresses this by treating simulation mechanics as a formal, version-controlled specification with:

- Explicit separation between authoritative venue state and delayed participant observations
- Hand-calculated reference fixtures for every critical economic edge case
- Independent seeded randomness streams so strategy changes never perturb exogenous scenarios
- Mandatory baseline comparisons, including distinct fixed-spread agents and an abstaining control
- Sensitivity analysis across exchange costs, liquidity settings, and terminal settlement penalties

## Non-Goals (Phase 1)

Project QUOTE explicitly excludes the following from Phase 1:

- **No ML/RL initially:** No learned policies or reinforcement learning pipelines.
- **No live trading:** No connectivity to real exchanges, brokers, or production order management systems.
- **No paid APIs:** No external commercial data feeds or paid service dependencies.
- **No multi-asset coupling:** No correlated asset baskets or cross-asset hedging until later reviewed rounds.
- **No predictive signals or price impact:** Round 1 exogenous prices are independent random walks with no intentional alpha or adverse selection.
- **No passive exchange queues or advanced DP:** Only immediate-or-cancel (IOC) marketable limit orders are supported on the exchange.

## Provenance Assessment

**Original Competition Identification Status: `UNVERIFIED`.**

Public searches did not definitively identify a public competition matching all originally supplied characteristics (nine rounds, up to 300 linked assets, client RFQs, exchange trading, and the specified inference progression). Related public references differ materially:

- The official [IMC Prosperity 4 website](https://prosperity.imc.com/) describes five rounds with algorithmic and manual challenges.
- A [participant-authored Akuna challenge repository](https://github.com/ilkostas/Akuna-Capital-Virtual-Quantitative-Trading-Challenge-2026) describes RFQ market making in binary event contracts, which is secondary evidence and does not establish a match.

The original description may reflect a private competition, an educational environment, or a composite recollection; these are hypotheses only. Accordingly, Project QUOTE is recorded as an **independently specified research simulator** unless primary evidence (such as an official rulebook or organizer statement) establishes historical provenance.

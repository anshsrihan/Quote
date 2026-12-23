# Project QUOTE

Project QUOTE is an independently specified, deterministic research simulator for studying algorithmic market making, request-for-quote (RFQ) auctions, exchange hedging, and inventory risk under controlled synthetic conditions.

## Objectives

- **Causal Correctness:** Guarantee strict simulated-time ordering with zero look-ahead leakage between exogenous events, venue state, and participant observations.
- **Exact Accounting:** Enforce arbitrary-precision integer arithmetic across ticks, lots, and monetary subunits with full double-entry reconciliation.
- **Competitive Fairness:** Isolate participants behind identical latency and information boundaries with deterministic, registration-order-independent tie-breaking and allocation.
- **Reproducibility:** Produce identical canonical event streams, fills, balances, and scores across repeated runs using frozen configurations, seeds, and strategy versions.

## Provenance Status

> **Independently Specified Simulator (`UNVERIFIED` historical origin).**  
> Public searches did not identify an authoritative rulebook matching all characteristics of the originally described competition. Project QUOTE is therefore documented and built as an independently specified research simulator until primary evidence establishes otherwise. Historical identification is not a prerequisite for Phase 1.

## Current Phase Status

| Phase | Status | Scope |
| --- | --- | --- |
| **Phase 0** | **APPROVED** | Research direction, normative Round 1 specification, causality/accounting/risk rules, and evaluation methodology approved by the Research Director (`REQ-0001-phase0-kickoff`). |
| **Phase 1** | **IN PROGRESS** | Single-instrument simulator, reference baselines, primary agent, deterministic replay, audit reconciliation, scoring, and live React terminal visualization. |

Rounds 2–9 are **PROVISIONAL** and have not yet been scientifically approved or implemented.

## Planned Architecture

Project QUOTE is structured into three decoupled products:

1. **Competition Environment:** Integer-microsecond discrete-event simulation engine, venue state, RFQ auctioneer, exchange IOC matcher, accounting ledger, and risk enforcer.
2. **Trading Agent:** Strategy runner interfacing strictly through versioned, immutable observation batches and bounded action submissions using assigned random streams.
3. **Research & Competition Terminal:** Read-only React UI consuming projected events with sequence-based recovery. The terminal never generates authoritative prices, fills, PnL, or leaderboard values.

## Setup

### Prerequisites

- **Python 3.14** (virtual environment with fully pinned, hashed dependencies; `uv` is optional)
- **Node.js 22** (for the React terminal)

### Python Environment

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
# Install pinned, hashed dependencies once published in Phase 1
```

### Node Environment

```bash
node --version   # Expect v22.x
# Install terminal dependencies inside the terminal package once scaffolded in Phase 1
```

## Documentation

- [Project Vision](docs/PROJECT_VISION.md) — Scientific goals, research contribution, non-goals, and provenance assessment.
- [Architecture](docs/ARCHITECTURE.md) — Three-product layout, public API contract summary, and discrete-event design.
- [Competition Rules (Round 1)](docs/COMPETITION_RULES.md) — Normative Round 1 rules approved by the Research Director.
- [Agent Protocol](docs/AGENT_PROTOCOL.md) — Multi-agent responsibilities and file-based collaboration protocol.
- [Roadmap](docs/ROADMAP.md) — Provisional 9-round planning matrix and Phase 0 / Phase 1 boundaries.

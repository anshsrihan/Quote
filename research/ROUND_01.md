# Round 1 Normative Specification (`v1.0.0`)

**Project:** QUOTE  
**Specification Version:** `1.0.0` (frozen for Phase 1 implementation)  
**Source Authority:** `REQ-0001-phase0-kickoff` (`APPROVED`)

> All numerical defaults below are proposed synthetic design parameters for QUOTE. They carry no claim of historical competition authenticity or empirical calibration.

## 1. Reference Configuration Table

| Parameter | Symbol / Field | Default Value | Notes |
| --- | --- | --- | --- |
| Simulated clock unit | `timestamp_unit` | Microseconds (`int >= 0`) | Independent of wall-clock time |
| Trading interval | `[0, T)` | Configurable `T > 0` | Closing takes precedence at `t = T` |
| Action latency | `configured_action_latency` | `>= 1` µs (equal across agents) | Positive, deterministic by default |
| Instruments | `instrument_id` | 1 synthetic instrument | Multi-asset excluded in Round 1 |
| Initial midprice | `M0` | `10000` ticks | Positive integer |
| Midprice update interval | `update_interval_us` | `100000` µs (100 ms) | Constant between updates |
| Midprice increment | `Z(k)` | `{-1, 0, +1}` | Probabilities `{1/4, 1/2, 1/4}`; mean `0`, var `0.5` ticks² |
| Exchange half-spread | `h` | `2` ticks | `B = M - h`, `A = M + h` |
| Exchange displayed depth | `depth_per_side` | `20` lots per side | Replenished only at scheduled market updates |
| RFQ arrival process | `rfq_arrival` | Bernoulli on configurable grid | Independent seeded stream, zero price impact |
| RFQ client side | `client_side` | `{BUY, SELL}` equiprobable | Client BUY ⇒ dealer sells; Client SELL ⇒ dealer buys |
| RFQ quantity | `Q` | Positive integer lots | Full-quantity firm quotes only |
| RFQ reservation offset | `R` | Uniform `{1, 2, 3, 4}` ticks | `M_issue + R` (BUY), `M_issue - R` (SELL); distribution published |
| RFQ deadline | `D` | Exclusive, `D < T` | Arrival at `t == D` is late |
| Inventory limit | `L` | `50` lots | Hard limit: `I + B_pending <= L`, `I - S_pending >= -L` |
| Tick value | `V` | Positive integer subunits/tick/lot | Exact integer accounting |
| Fees | `f`, `f_terminal` | Explicit nonnegative integers | Applied on executed quantity only |
| Terminal half-spread | `h_terminal` | `2` ticks | Guaranteed synthetic liquidation facility |
| Randomness domains | `seed_domains` | `prices`, `rfqs`, `auction_ties`, `exchange_alloc`, `agent:<id>` | Independent seeded streams |

## 2. Priority Queue & Event Causality

Queue key: `(processing_ts, event_priority, deterministic_sequence)`.

For every timestamp `t < T`, process in strict order:
1. **Exogenous updates:** Scheduled market midprice/depth updates and RFQ creations.
2. **Expiries & resolutions:** Scheduled quote expiries and RFQ auction evaluations at `D`.
3. **Inbound participant actions:** Actions whose arrival timestamp `d + configured_action_latency == t`.
4. **Recipient deliveries & decisions:** Deliver events with `available_ts <= t` in immutable batches; invoke each agent once per timestamp; collect all decisions before processing any resulting action.

At `t == T`, **closing takes precedence** over all trading events.

## 3. State Machines

### 3.1 Session State Machine

```text
CREATED -> INITIALIZED -> RUNNING -> CLOSING -> SETTLED -> FINALIZED
```

Invalid transitions must be rejected. Pause and replay must never alter simulated time or economic outcomes.

### 3.2 RFQ State Machine

```text
OPEN -> RESOLVED_FILLED      (at D, >= 1 eligible quote within reservation inclusive)
OPEN -> RESOLVED_NO_TRADE    (at D, no eligible quote within reservation)
OPEN -> CANCELLED_AT_CLOSE   (at T, if still open at close)
```

One active quote per agent per RFQ. Valid quotes expire at `D` immediately after auction evaluation. Losing and expired reservations release atomically.

### 3.3 Action Types & Rejection Codes

**Actions** (each carries a unique `action_id`): `SubmitQuote`, `ReplaceQuote`, `CancelQuote`, `DeclineRFQ`, `SubmitIOC`.

**Stable rejection codes:** `LATE` (at/after `D` or `T`), `INVALID` (bad types/floats/bounds), `DUPLICATE` (reused `action_id`), `UNKNOWN` (missing RFQ/quote/instrument), `NONMARKETABLE` (IOC limit misses arrival B/A), `RISK_REJECTED` (violates `L`).

## 4. Public & Private Event Contract

Minimum event envelope: `schema_version`, `run_id`, `event_id`, `sequence`, `event_type`, `event_ts`, `available_ts`, `instrument_id`, `recipient_scope`, `correlation_id`, `payload`.

- **Public events:** `SessionStarted`, `MarketSnapshot`, `MarketUpdate`, `RFQOpened`, `RFQClosed`, `SessionEnded`.
- **Private events:** `QuoteAccepted`, `QuoteRejected`, `QuoteCancelled`, `QuoteExpired`, `RFQOutcome`, `OrderAccepted`, `OrderRejected`, `Fill`, `OrderExpired`, `RiskSnapshot`, `Settlement`.

## 5. Exchange Execution Rules

- Order type: **IOC marketable limit only** (no passive orders, no participant crossing, no synthetic infinite fills).
- Buy fills at venue ask `A` iff `limit >= A`; Sell fills at venue bid `B` iff `limit <= B`.
- Simultaneous competing orders allocate via a deterministic seeded uniform permutation independent of registration/callback order.
- Resulting depth changes publish with configured feed latency.

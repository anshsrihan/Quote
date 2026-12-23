# Architecture

Project QUOTE separates simulation authority, strategy execution, and visualization into three distinct products connected by versioned, language-independent event and action contracts.

## Three Products

### 1. Competition Environment

The Competition Environment is the sole source of economic truth. It owns:

- The simulated integer-microsecond clock and priority queue
- Exogenous market price and RFQ generators (independent seeded streams)
- Authoritative venue state (exchange book, live RFQs, active quotes, risk reservations)
- Auction resolution and exchange IOC matching
- Append-only audit ledger with explicit counterparty balancing
- Hard inventory risk enforcement and terminal settlement

### 2. Trading Agent

Trading Agents are isolated research strategies (trusted local components in Round 1) that:

- Receive immutable observations via initialization, observation-batch, and session-end callbacks
- Return bounded action collections using only their assigned random streams
- Never access authoritative venue state, hidden client limits, future events, competitor submissions, or engine random state

### 3. Research & Competition Terminal

The React terminal is a read-only visualization layer that:

- Consumes actual projected events with sequence-based recovery
- Reconstructs display views for live sessions and historical event replays
- Never generates authoritative prices, fills, PnL, or leaderboard values
- Can be disconnected or disabled without altering canonical simulation outcomes

## Separation of Concerns

The environment maintains three strictly separated streams:

| Stream | Purpose |
| --- | --- |
| **Authoritative Audit Stream** | Append-only ground truth containing every event, fill, counterparty entry, and settlement. |
| **Information-Filtered Strategy Stream** | Participant-specific events delivered at `available_ts` containing only entitled observations. |
| **Read-Only UI Projection** | Event feed consumed by the React terminal with sequence numbers for gapless recovery. |

**Replay** consumes recorded events to reconstruct balances and leaderboard entries exactly without rerunning strategies. **Deterministic resimulation** reruns the engine from frozen configuration, scenario seeds, strategy versions, and runtime metadata.

## Integer-Microsecond Discrete-Event Design

- Simulated time uses nonnegative integer microseconds on a clock completely independent of wall time.
- The priority queue is ordered strictly by `(processing_ts, event_priority, deterministic_sequence)`.
- Every externally observable event carries `event_id`, `event_ts` (occurrence at source), and `available_ts` (earliest delivery to recipient), with `available_ts >= event_ts`.
- Python arbitrary-precision integers represent all authoritative prices, quantities, fees, cash, and inventory values internally.
- Potentially unsafe JavaScript integers are serialized as decimal strings and handled with exact integer arithmetic on the client side.

## Public API Contract Summary

### Event Envelope

Minimum required fields for every event:

- `schema_version`
- `run_id`
- `event_id`
- `sequence`
- `event_type`
- `event_ts`
- `available_ts`
- `instrument_id`
- `recipient_scope`
- `correlation_id`
- `payload` (typed)

### Public Events

- `SessionStarted`
- `MarketSnapshot`
- `MarketUpdate`
- `RFQOpened`
- `RFQClosed`
- `SessionEnded`

### Private Events

- `QuoteAccepted`
- `QuoteRejected`
- `QuoteCancelled`
- `QuoteExpired`
- `RFQOutcome`
- `OrderAccepted`
- `OrderRejected`
- `Fill`
- `OrderExpired`
- `RiskSnapshot`
- `Settlement`

### Actions

Every action carries a unique action ID for idempotency:

- `SubmitQuote`
- `ReplaceQuote`
- `CancelQuote`
- `DeclineRFQ`
- `SubmitIOC`

### Rejection Codes

Stable, machine-readable rejection codes cover:

- `late` — arrived at or after deadline or session close
- `invalid` — malformed payload, non-integer numeric inputs, or out-of-bounds values
- `duplicate` — reused action ID
- `unknown` — unrecognized RFQ, quote, or instrument reference
- `nonmarketable` — IOC limit does not cross the current top of book (where applicable)
- `risk_rejected` — would violate the hard inventory limit including pending commitments

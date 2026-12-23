# Competition Rules (Round 1 — Normative Specification)

Status: **APPROVED** by Research Director (`REQ-0001-phase0-kickoff`).  
These rules define the initial normative Round 1 simulator specification, subject to version-controlled amendments. All numerical defaults below are synthetic design parameters for Project QUOTE.

## 1. Time Model & Session Lifecycle

- Simulated time uses nonnegative integer microseconds, independent of wall-clock time.
- The trading interval is `[0, T)`.
- Events are dispatched from a priority queue ordered by `(processing_ts, event_priority, deterministic_sequence)`.
- Every externally observable event carries `event_ts` (source occurrence) and `available_ts` (earliest recipient delivery), with `available_ts >= event_ts`.
- Actions generated at decision time `d` reach the venue at `d + configured_action_latency`. Action latency must be at least 1 microsecond and is equal and deterministic across competitors in the default scenario.
- Valid session states are `CREATED`, `INITIALIZED`, `RUNNING`, `CLOSING`, `SETTLED`, and `FINALIZED`. Invalid transitions are rejected.
- Pause and replay never alter simulated time or economic outcomes.

## 2. Event Ordering & Causality

For each timestamp strictly before `T`, categories are processed in exact order:

1. Exogenous market updates and RFQ creation
2. Scheduled expiries and RFQ resolutions
3. Inbound participant actions
4. Recipient deliveries and strategy decisions

- At `T`, closing takes precedence over all trading events. Deadline equality is late.
- Agents receive only events with `available_ts <= decision_time` and permitted by their information entitlement.
- Simultaneous observations are batched before invoking each agent once. All decisions are collected against immutable recipient-specific snapshots before processing any resulting action.
- Authoritative venue state is kept strictly separate from delayed participant state.
- Future events, hidden client limits, competitor submissions, latent prices, engine random state, and undisclosed fills are never exposed.

## 3. Price Process (Round 1)

- Single synthetic instrument with integer midprice `M` in ticks.
- Reference defaults: `M0 = 10000` ticks, update interval `100000` microseconds.
- Independent increments `Z` in `{-1, 0, +1}` with probabilities `{1/4, 1/2, 1/4}`: `M(k+1) = M(k) + Z(k)`.
  - Theoretical increment mean: `0`.
  - Theoretical increment variance: `0.5` ticks².
- Initial price and session support avoid nonpositive executable prices (or use an explicitly defined and tested reflecting lower boundary).
- Between updates, prices remain constant.
- Exchange bid `B = M - h` and ask `A = M + h` with integer `h >= 1` (reference default `h = 2`).
- Round 1 has no intentional predictive signal, price impact, or adverse selection.

## 4. RFQ Mechanics

- Generated independently of price increments via a separate seeded stream (Bernoulli arrivals on a configurable grid, equiprobable client sides, positive integer sizes).
- Each RFQ has an immutable ID, instrument, client side, positive integer quantity `Q`, issue time, and exclusive deadline `D < T`.
- Identical public terms are broadcast simultaneously to all participants.
- Client `BUY` means the winning dealer sells `Q`. Client `SELL` means the winning dealer buys `Q`.
- RFQ states: `OPEN`, `RESOLVED_FILLED`, `RESOLVED_NO_TRADE`, `CANCELLED_AT_CLOSE`.
- Participants may submit a single-sided firm price for the full quantity `Q`, or decline.
- One active quote per agent per RFQ; atomic replacement and cancellation are allowed strictly before `D`. A replacement failing validation preserves the existing quote.
- Valid quotes expire at `D` immediately after auction evaluation.
- Hidden client reservation price is fixed at issuance: `M_issue + R` (client `BUY`) or `M_issue - R` (client `SELL`), where `R` is sampled uniformly from `{1, 2, 3, 4}` ticks in the reference scenario (distribution published, realized value hidden).
- At `D`, the lowest eligible ask (client `BUY`) or highest eligible bid (client `SELL`) wins, subject to the reservation price inclusive. Execution occurs for full `Q` at the winner's submitted price.
- Losing and expired reservations are released atomically. Private outcomes are delivered with configured latency. Competitor prices remain confidential by default.

## 5. Exchange IOC Execution & Hedging

- Shared external top-of-book with bid `B`, ask `A`, and finite integer displayed quantities per side (reference default `20` units each, replenished only at scheduled market updates).
- Supports immediate-or-cancel (IOC) marketable limit orders only:
  - Buy executes at `A` when `limit >= A`.
  - Sell executes at `B` when `limit <= B`.
- Fills up to remaining displayed quantity; expires residual immediately; charges explicit fees on executed quantity only.
- Orders execute against venue state at **arrival**, never against an earlier observed book.
- Resulting depth changes are published with feed latency.
- No passive exchange orders, infinite fills, participant crossing, implicit price improvement, or automatic free hedging.
- An agent responding to an RFQ fill may hedge only after its fill notification arrives and its hedge action reaches the venue.

## 6. Accounting Invariants

- All authoritative values use arbitrary-precision integers: price ticks, lots, monetary subunits, tick value `V` (monetary subunits per tick per lot), and nonnegative fees `f`. Floating-point authoritative inputs are rejected.
- Signed fill quantity `q` is positive for dealer purchases and negative for dealer sales.
- For fill `(q, p, f)`, update atomically: `I' = I + q` and `C' = C - q*p*V - f`.
- Equal initial cash `C0` and zero initial inventory. At mark `M`, equity `E = C + I*M*V` and net PnL `= E - C0`. Realized PnL is never added separately to marked equity.
- Rejected, cancelled, expired, and unfilled quantities cause zero cash or inventory changes.
- Explicit external client, exchange, and fee counterparties balance the audit ledger exactly.
- Every fill and settlement has a unique immutable identifier and is applied exactly once.

*Reference check:* Buy 3 lots at 100 ticks, sell 3 lots at 104 ticks, `V = 10`, fee `2` per fill → final inventory `0`, net PnL `= 116` monetary subunits.

## 7. Risk Limits

- Hard absolute inventory limit `L` in lots (reference default `L = 50`).
- Let `B_pending` be the sum of all remaining potentially executable dealer purchases and `S_pending` the analogous positive sum of dealer sales (including all live RFQ quotes and accepted exchange orders).
- Admit an action only if `I + B_pending <= L` and `I - S_pending >= -L` after incorporating the proposed action.
- Never offset opposite pending orders or assume a future hedge will execute.
- Outbound actions in transit carry no venue reservation until arrival; venue validation is mandatory.
- Cancellations release capacity only when processed. Replacements update reservations atomically.
- Orders exceeding capacity are rejected in full (never silently resized).
- Maximum order size, price bounds, and action count limits are published in scenario configuration.

## 8. Terminal Settlement

- At `T`, stop accepting trading actions, cancel all outstanding commitments, release reservations, and freeze the last authoritative midprice `M*` from strictly before `T`.
- Residual inventory settles via a deterministic synthetic liquidation fill `q = -I` at `M* - h_terminal` (long) or `M* + h_terminal` (short), with configurable `h_terminal` (default `2` ticks) and per-lot fee `f_terminal`.
- Final cash: `C + I*M**V - |I|*(h_terminal*V + f_terminal)`. Final inventory must equal `0`.
- Official score: `final_cash - C0`. Pre-settlement marked PnL, terminal cost, and final score are reported separately.
- Sensitivity experiments must benchmark alternate settlement penalties, including zero.

## 9. Tie-Breaking & Fairness Rules

- **RFQ Auction Ties:** Break equal-price ties uniformly using a reproducible draw keyed by `(scenario_seed, rfq_id, canonical_tied_participant_set)`. Never use callback order or registration order.
- **Exchange Contention:** Allocate simultaneous competing IOC orders using a deterministic seeded uniform permutation independent of participant registration and callback order.
- **Randomness Isolation:** Maintain independent seeded randomness domains for prices, RFQs, auction ties, exchange allocation, and individual agents. Strategy changes must never alter exogenous scenario streams.
- **Equal Access:** All participants receive identical public information and default latency parameters.

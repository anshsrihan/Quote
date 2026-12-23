# Accounting and Risk Specification

**Project:** QUOTE — Round 1 Normative Accounting Spec (`v1.0.0`)  
**Status:** Phase 0 Specification (implementation and automated fixture checks pending Phase 1)  
**Source Authority:** `REQ-0001-phase0-kickoff` (`APPROVED`)

## 1. Exact Integer Arithmetic Rules

- **No floating-point rule:** All authoritative economic quantities use exact arbitrary-precision integers (Python `int` internally). Floating-point inputs for prices, quantities, tick values, cash, or fees must be rejected.
- **Units:**
  - Prices: integer **ticks** (`p`, `M`, `B`, `A`).
  - Quantities: integer **lots** (`Q > 0`, signed fill `q`).
  - Monetary values: integer **monetary subunits** (cash `C`, equity `E`, fees `f ≥ 0`).
  - Tick value: positive integer `V` in monetary subunits per tick per lot.
- **JavaScript serialization:** Potentially unsafe integers (beyond `Number.MAX_SAFE_INTEGER`) are serialized as **decimal strings** in external JSON payloads and parsed with exact integer handling (e.g., `BigInt`) on the client.

## 2. Core Accounting Formulas

Let each competitor start with identical initial cash `C0` and zero inventory `I0 = 0`.

- **Signed fill quantity `q`:**
  - `q > 0`: dealer purchase (buy).
  - `q < 0`: dealer sale (sell).
- **Atomic fill update** at execution price `p` and nonnegative fee `f`:
  $$I' = I + q$$
  $$C' = C - q \cdot p \cdot V - f$$
- **Marked equity at midprice `M`:**
  $$E = C + I \cdot M \cdot V$$
- **Net PnL:**
  $$\text{Net PnL} = E - C_0$$
  Never add realized PnL separately to marked equity.
- **Instantaneous equity deltas:**
  - From a fill at constant mark `M`: $\Delta E = q \cdot (M - p) \cdot V - f$
  - From a mark change without fills: $\Delta E = I \cdot (M_{\text{new}} - M_{\text{old}}) \cdot V$

## 3. Ledger Invariants and Counterparty Balancing

1. **Reconstruction:** `I` equals the sum of all signed fills (including settlement). `C` equals `C0` minus the sum of all signed execution notionals (`q * p * V`) and all fees `f`. Both must be independently reconstructable from the immutable ledger without invoking any strategy.
2. **No side effects for non-fills:** Rejected, cancelled, expired, and unfilled quantities cause zero cash or inventory changes. Reservations affect risk capacity only.
3. **Counterparty reconciliation:** Maintain explicit external `CLIENT`, `EXCHANGE`, and `FEE` counterparties (or equivalent balancing entries). Aggregate cash and inventory changes across all counterparties must sum to zero.
4. **Idempotency & conservation:** Every fill and settlement carries a unique immutable identifier and is applied exactly once. Partial fills conserve original order quantity across filled and expired quantities.

## 4. Worked Example (Normative Check)

Given `C0 = 0`, `I0 = 0`, `V = 10` subunits/tick/lot, fee `f = 2` subunits per fill:

1. **Buy 3 lots at 100 ticks** (`q = +3`, `p = 100`, `f = 2`):
   - `I' = 0 + 3 = 3`
   - `C' = 0 - (3 * 100 * 10) - 2 = -3002`
2. **Sell 3 lots at 104 ticks** (`q = -3`, `p = 104`, `f = 2`):
   - `I'' = 3 + (-3) = 0`
   - `C'' = -3002 - (-3 * 104 * 10) - 2 = -3002 + 3120 - 2 = 116`
3. **Final state:** `I = 0`, `E = 116 + 0 = 116`, **Net PnL = 116 monetary subunits**.

## 5. Hard Inventory Risk Limits

- Limit `L` in lots (Round 1 default: `L = 50`).
- For authoritative inventory `I`, let:
  - `B_pending` = sum of all remaining potentially executable dealer purchase lots across live RFQ quotes and accepted exchange orders.
  - `S_pending` = sum of all remaining potentially executable dealer sale lots across live RFQ quotes and accepted exchange orders (stored as nonnegative).
- **Admission condition** (after incorporating proposed action):
  $$I + B_{\text{pending}} \le L \quad \text{and} \quad I - S_{\text{pending}} \ge -L$$
- Never net opposite pending orders or assume a future hedge will execute.
- Outbound actions in transit hold **no** venue reservation until arrival; venue validation is mandatory even after local prechecks.
- Cancellations release capacity only when processed at the venue.
- Replacements swap reservations atomically; failed replacements preserve the existing quote and reservation.
- Orders exceeding capacity are rejected in full (never silently resized).

## 6. Terminal Settlement Formula

At `t = T`:
1. Stop accepting trading actions, cancel all outstanding commitments, release all reservations.
2. Freeze the last authoritative midprice `M*` from strictly before `T`.
3. Apply a single settlement fill `q = -I` at synthetic liquidation price:
   - Long (`I > 0`): `p_settle = M* - h_terminal`
   - Short (`I < 0`): `p_settle = M* + h_terminal`
   - Flat (`I = 0`): no cash adjustment.
4. Charge explicit per-lot terminal fee `f_terminal ≥ 0` on `|I|`.
5. **Final cash:**
   $$C_{\text{final}} = C + I \cdot M^* \cdot V - |I| \cdot (h_{\text{terminal}} \cdot V + f_{\text{terminal}})$$
6. **Final inventory:** `0`. **Official score:** `C_final - C0`. Report pre-settlement marked PnL, terminal cost, and final score separately. Do not double-count `h_terminal` or `f_terminal`.

## 7. Hand-Calculated Test Fixture Specifications (16 Fixtures)

Unless stated otherwise, fixtures assume `C0 = 0`, `I0 = 0`, `V = 10`, `L = 50`, `M* = 10000`, `h = 2`, `h_terminal = 2`, `f_terminal = 0`, RFQ fee = `0`, exchange fee = `0`.

| ID | Scenario | Inputs / Actions | Expected Outcome (`I`, `C`, or Status) |
| --- | --- | --- | --- |
| **F-01** | Reference round-trip with fees | Buy 3 @ 100 (`f=2`), Sell 3 @ 104 (`f=2`) | `I = 0`, `C = 116`, `Net PnL = 116` |
| **F-02** | RFQ client BUY fill | Client BUY `Q=5`, `M_issue=10000`, `R=3` (limit 10003). Dealer quote `10002` | Dealer sells 5 (`q=-5`) @ 10002 → `I = -5`, `C = +500100` |
| **F-03** | RFQ client SELL fill | Client SELL `Q=4`, `M_issue=10000`, `R=2` (limit 9998). Dealer quote `9999` | Dealer buys 4 (`q=+4`) @ 9999 → `I = +4`, `C = -399960` |
| **F-04** | RFQ no-trade (beyond reservation) | Client BUY `Q=5`, `M_issue=10000`, `R=2` (limit 10002). Best ask `10003` | `RESOLVED_NO_TRADE`; `I = 0`, `C = 0`, reservation released |
| **F-05** | RFQ reservation-inclusive boundary | Client BUY `Q=2`, `M_issue=10000`, `R=2` (limit 10002). Ask `10002` | Eligible & filled @ 10002 (`q=-2`) → `I = -2`, `C = +200040` |
| **F-06** | RFQ exact-price tie | Two dealers quote `10001` on client BUY `Q=5` (limit `10003`) | Uniform seeded draw selects 1 winner (full `Q=5` @ 10001); loser `I=0, C=0` |
| **F-07** | RFQ exact deadline | Deadline `D=500000`; quote arrives at `499999`, `500000`, `500001` | Only `499999` eligible; `500000` and `500001` rejected as late (`DEADLINE`) |
| **F-08** | Atomic quote replace (valid & invalid) | Active quote `10002` (`Q=5`). Replace w/ valid `10001` (`Q=5`), then invalid `Q=60` | First atomically updates to `10001`; second rejected, preserves `10001` (`Q=5`) |
| **F-09** | Cancel in transit | `I=45`, active BUY quote `Q=5`. Cancel sent at `t`, arrives `t+10`. New BUY `Q=1` arrives `t+5` | New BUY rejected (`I + B_pending = 51 > 50`); cancel releases at `t+10` |
| **F-10** | Overlapping opposing commitments | `I=0`, active BUY `Q=40`, active SELL `Q=40`. Submit BUY `Q=11` | Rejected (`0 + 40 + 11 = 51 > 50`); opposing SELL does not offset |
| **F-11** | Exchange partial IOC fill | Displayed ask `A=10002`, depth `6`. Submit IOC BUY `Q=10` @ `10002` (`f=1`/fill) | Fill `q=+6` @ `10002` (`f=1`), `4` expired → `I = +6`, `C = -600121`, depth → `0` |
| **F-12** | Stale book observation | Agent sees `A=10002`; book moves to `A=10005` before arrival. IOC BUY limit `10002` | Nonmarketable at arrival → `0` filled, `I = 0`, `C = 0` |
| **F-13** | Exact position boundary | `I=45`, submit BUY `Q=5` (OK), then submit BUY `Q=1` | First accepted (`45+5=50`); second rejected (`50+1>50`) |
| **F-14** | Long terminal settlement | Pre-settlement `I=+5`, `C=-500000`, `M*=10000`, `h_terminal=2`, `f_terminal=1` | Terminal cost `5*(20+1)=105`; `C_final = -500000 + 500000 - 105 = -105`, `I=0` |
| **F-15** | Short terminal settlement | Pre-settlement `I=-4`, `C=+400000`, `M*=10000`, `h_terminal=2`, `f_terminal=1` | Terminal cost `4*(20+1)=84`; `C_final = +400000 - 400000 - 84 = -84`, `I=0` |
| **F-16** | Flat terminal settlement | Pre-settlement `I=0`, `C=+250`, `M*=10000`, `h_terminal=2`, `f_terminal=1` | No settlement fill; `C_final = +250`, `I=0`, terminal cost `0` |

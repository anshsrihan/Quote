"""Exact-integer double-entry accounting ledger and terminal settlement."""

from collections.abc import Iterable
from dataclasses import dataclass

FEE_COLLECTOR = "FEE_COLLECTOR"


def require_int(value: object, name: str) -> int:
    """Return value if it is a strict Python int (rejecting bool and non-ints)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be a strict int, got {type(value).__name__}: {value!r}")
    return value


def _require_non_empty_str(value: object, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a non-empty str, got {value!r}")
    return value


@dataclass(frozen=True)
class LedgerEntry:
    """Immutable record of a single applied fill or terminal settlement."""

    fill_id: str
    sequence: int
    event_ts: int
    venue: str
    agent_id: str
    counterparty: str
    instrument_id: str
    signed_qty: int
    price_ticks: int
    tick_value: int
    fee: int
    cash_delta: int
    inventory_delta: int
    is_settlement: bool = False
    client_volume_delta: int = 0


@dataclass
class AgentAccount:
    """Mutable exact-integer account state for a single trading agent."""

    agent_id: str
    initial_cash: int
    cash: int
    inventory: int
    fees_paid: int
    client_volume: int
    turnover: int
    rfq_wins: int
    exchange_fills: int
    pre_settlement_pnl: int | None
    terminal_cost: int
    peak_equity: int
    max_drawdown: int


class AccountingLedger:
    """Zero-float double-entry ledger with replay verification and conservation checks."""

    FEE_COLLECTOR = FEE_COLLECTOR

    def __init__(
        self,
        agent_ids: Iterable[str],
        initial_cash: int,
        tick_value: int,
        instrument_id: str,
    ) -> None:
        self.initial_cash = require_int(initial_cash, "initial_cash")
        self.tick_value = require_int(tick_value, "tick_value")
        if self.tick_value <= 0:
            raise ValueError(f"tick_value must be positive, got {self.tick_value}")
        self.instrument_id = _require_non_empty_str(instrument_id, "instrument_id")

        self.accounts: dict[str, AgentAccount] = {}
        for agent_id in agent_ids:
            aid = _require_non_empty_str(agent_id, "agent_id")
            if aid in self.accounts:
                raise ValueError(f"Duplicate agent_id: {aid!r}")
            self.accounts[aid] = AgentAccount(
                agent_id=aid,
                initial_cash=self.initial_cash,
                cash=self.initial_cash,
                inventory=0,
                fees_paid=0,
                client_volume=0,
                turnover=0,
                rfq_wins=0,
                exchange_fills=0,
                pre_settlement_pnl=None,
                terminal_cost=0,
                peak_equity=self.initial_cash,
                max_drawdown=0,
            )

        self.entries: list[LedgerEntry] = []
        self._applied_fill_ids: set[str] = set()
        self._counterparty_cash: dict[str, int] = {}
        self._counterparty_inventory: dict[str, int] = {}

    def _get_account(self, agent_id: str) -> AgentAccount:
        try:
            return self.accounts[agent_id]
        except KeyError:
            raise KeyError(f"Unknown agent_id: {agent_id!r}") from None

    def apply_fill(
        self,
        *,
        fill_id: str,
        event_ts: int,
        venue: str,
        agent_id: str,
        counterparty: str,
        signed_qty: int,
        price_ticks: int,
        fee: int,
        is_settlement: bool = False,
        mark_ticks: int | None = None,
    ) -> LedgerEntry:
        """Apply a fill atomically using exact integer arithmetic."""
        fid = _require_non_empty_str(fill_id, "fill_id")
        if fid in self._applied_fill_ids:
            raise ValueError(f"Duplicate fill_id: {fid!r}")

        ts = require_int(event_ts, "event_ts")
        v = _require_non_empty_str(venue, "venue")
        cp = _require_non_empty_str(counterparty, "counterparty")
        qty = require_int(signed_qty, "signed_qty")
        if qty == 0:
            raise ValueError("signed_qty must be non-zero")
        px = require_int(price_ticks, "price_ticks")
        if px < 0:
            raise ValueError(f"price_ticks must be non-negative, got {px}")
        fee_int = require_int(fee, "fee")
        if fee_int < 0:
            raise ValueError(f"fee must be non-negative, got {fee_int}")
        if not isinstance(is_settlement, bool):
            raise TypeError(f"is_settlement must be bool, got {type(is_settlement).__name__}")
        mark = None if mark_ticks is None else require_int(mark_ticks, "mark_ticks")

        account = self._get_account(agent_id)

        notional = qty * px * self.tick_value
        cash_delta = -notional - fee_int
        inventory_delta = qty
        is_client_rfq = v == "RFQ" and not is_settlement
        client_volume_delta = abs(qty) if is_client_rfq else 0

        entry = LedgerEntry(
            fill_id=fid,
            sequence=len(self.entries) + 1,
            event_ts=ts,
            venue=v,
            agent_id=account.agent_id,
            counterparty=cp,
            instrument_id=self.instrument_id,
            signed_qty=qty,
            price_ticks=px,
            tick_value=self.tick_value,
            fee=fee_int,
            cash_delta=cash_delta,
            inventory_delta=inventory_delta,
            is_settlement=is_settlement,
            client_volume_delta=client_volume_delta,
        )

        account.cash += cash_delta
        account.inventory += inventory_delta
        account.fees_paid += fee_int
        account.turnover += abs(qty)
        if is_client_rfq:
            account.client_volume += client_volume_delta
            account.rfq_wins += 1
        if v == "EXCHANGE":
            account.exchange_fills += 1

        self._counterparty_cash[cp] = self._counterparty_cash.get(cp, 0) + notional
        self._counterparty_inventory[cp] = self._counterparty_inventory.get(cp, 0) - qty
        self._counterparty_cash[FEE_COLLECTOR] = (
            self._counterparty_cash.get(FEE_COLLECTOR, 0) + fee_int
        )

        self._applied_fill_ids.add(fid)
        self.entries.append(entry)

        if mark is not None:
            self.update_drawdown(mark)

        return entry

    def equity(self, agent_id: str, mark_ticks: int) -> int:
        """Mark-to-market equity in exact integer currency units."""
        mark = require_int(mark_ticks, "mark_ticks")
        account = self._get_account(agent_id)
        return account.cash + account.inventory * mark * self.tick_value

    def net_pnl(self, agent_id: str, mark_ticks: int) -> int:
        """Mark-to-market net PnL relative to initial cash."""
        account = self._get_account(agent_id)
        return self.equity(agent_id, mark_ticks) - account.initial_cash

    def update_drawdown(self, mark_ticks: int) -> None:
        """Update peak equity and max drawdown for all agents at mark_ticks."""
        mark = require_int(mark_ticks, "mark_ticks")
        for account in self.accounts.values():
            eq = account.cash + account.inventory * mark * self.tick_value
            if eq > account.peak_equity:
                account.peak_equity = eq
            drawdown = account.peak_equity - eq
            if drawdown > account.max_drawdown:
                account.max_drawdown = drawdown

    def settle_agent(
        self,
        fill_id: str,
        event_ts: int,
        agent_id: str,
        frozen_mid_ticks: int,
        terminal_half_spread_ticks: int,
        terminal_fee_per_lot: int,
    ) -> LedgerEntry | None:
        """Flatten an agent's terminal inventory against the frozen mid."""
        mid = require_int(frozen_mid_ticks, "frozen_mid_ticks")
        half_spread = require_int(terminal_half_spread_ticks, "terminal_half_spread_ticks")
        fee_per_lot = require_int(terminal_fee_per_lot, "terminal_fee_per_lot")
        if half_spread < 0:
            raise ValueError(
                f"terminal_half_spread_ticks must be non-negative, got {half_spread}"
            )
        if fee_per_lot < 0:
            raise ValueError(f"terminal_fee_per_lot must be non-negative, got {fee_per_lot}")

        account = self._get_account(agent_id)
        pre_pnl = self.net_pnl(agent_id, mid)
        account.pre_settlement_pnl = pre_pnl

        inv = account.inventory
        if inv == 0:
            account.terminal_cost = 0
            return None

        liquidation_price = mid - half_spread if inv > 0 else mid + half_spread
        if liquidation_price < 0:
            raise ValueError(
                f"Negative terminal liquidation price ({liquidation_price}) for "
                f"mid={mid}, terminal_half_spread_ticks={half_spread}"
            )
        abs_inv = abs(inv)
        fee = abs_inv * fee_per_lot
        terminal_cost = abs_inv * (half_spread * self.tick_value + fee_per_lot)

        entry = self.apply_fill(
            fill_id=fill_id,
            event_ts=event_ts,
            venue="TERMINAL_SETTLEMENT",
            agent_id=agent_id,
            counterparty="TERMINAL_SETTLEMENT",
            signed_qty=-inv,
            price_ticks=liquidation_price,
            fee=fee,
            is_settlement=True,
            mark_ticks=mid,
        )
        account.terminal_cost = terminal_cost

        if account.inventory != 0:
            raise AssertionError(
                f"Settlement left non-zero inventory for {agent_id}: {account.inventory}"
            )
        if account.cash - account.initial_cash != pre_pnl - terminal_cost:
            raise AssertionError(
                f"Settlement PnL mismatch for {agent_id}: "
                f"{account.cash - account.initial_cash} != {pre_pnl - terminal_cost}"
            )

        return entry

    def verify_invariants(self) -> None:
        """Independently replay entries and verify exact conservation invariants."""
        recon_cash = {aid: acc.initial_cash for aid, acc in self.accounts.items()}
        recon_inv = {aid: 0 for aid in self.accounts}
        recon_cp_cash: dict[str, int] = {}
        recon_cp_inv: dict[str, int] = {}

        for idx, entry in enumerate(self.entries, start=1):
            if entry.sequence != idx:
                raise AssertionError(f"Sequence gap at index {idx}: got {entry.sequence}")
            notional = entry.signed_qty * entry.price_ticks * entry.tick_value
            expected_cash_delta = -notional - entry.fee
            if entry.cash_delta != expected_cash_delta:
                raise AssertionError(
                    f"Cash delta mismatch on {entry.fill_id}: "
                    f"{entry.cash_delta} != {expected_cash_delta}"
                )
            if entry.inventory_delta != entry.signed_qty:
                raise AssertionError(
                    f"Inventory delta mismatch on {entry.fill_id}: "
                    f"{entry.inventory_delta} != {entry.signed_qty}"
                )

            recon_cash[entry.agent_id] += entry.cash_delta
            recon_inv[entry.agent_id] += entry.inventory_delta
            recon_cp_cash[entry.counterparty] = recon_cp_cash.get(entry.counterparty, 0) + notional
            recon_cp_inv[entry.counterparty] = (
                recon_cp_inv.get(entry.counterparty, 0) - entry.signed_qty
            )
            recon_cp_cash[FEE_COLLECTOR] = recon_cp_cash.get(FEE_COLLECTOR, 0) + entry.fee

        for aid, acc in self.accounts.items():
            if acc.cash != recon_cash[aid]:
                raise AssertionError(f"Cash mismatch for {aid}: {acc.cash} != {recon_cash[aid]}")
            if acc.inventory != recon_inv[aid]:
                raise AssertionError(
                    f"Inventory mismatch for {aid}: {acc.inventory} != {recon_inv[aid]}"
                )

        if self._counterparty_cash != recon_cp_cash:
            raise AssertionError("Counterparty cash balances do not match replayed entries")
        if self._counterparty_inventory != recon_cp_inv:
            raise AssertionError("Counterparty inventory balances do not match replayed entries")

        total_agent_cash_delta = sum(acc.cash - acc.initial_cash for acc in self.accounts.values())
        total_cp_cash_delta = sum(self._counterparty_cash.values())
        if total_agent_cash_delta + total_cp_cash_delta != 0:
            raise AssertionError(
                f"Cash conservation violated: agent={total_agent_cash_delta}, "
                f"counterparty={total_cp_cash_delta}"
            )

        total_agent_inv_delta = sum(acc.inventory for acc in self.accounts.values())
        total_cp_inv_delta = sum(self._counterparty_inventory.values())
        if total_agent_inv_delta + total_cp_inv_delta != 0:
            raise AssertionError(
                f"Inventory conservation violated: agent={total_agent_inv_delta}, "
                f"counterparty={total_cp_inv_delta}"
            )

    def snapshot(self, mark_ticks: int) -> list[dict[str, int | str | None]]:
        """Return leaderboard rows sorted by net_pnl desc, then agent_id asc."""
        mark = require_int(mark_ticks, "mark_ticks")
        rows: list[dict[str, int | str | None]] = []
        for aid, acc in self.accounts.items():
            eq = acc.cash + acc.inventory * mark * self.tick_value
            rows.append(
                {
                    "agent_id": aid,
                    "net_pnl": eq - acc.initial_cash,
                    "equity": eq,
                    "cash": acc.cash,
                    "inventory": acc.inventory,
                    "fees_paid": acc.fees_paid,
                    "client_volume": acc.client_volume,
                    "turnover": acc.turnover,
                    "rfq_wins": acc.rfq_wins,
                    "exchange_fills": acc.exchange_fills,
                    "pre_settlement_pnl": acc.pre_settlement_pnl,
                    "terminal_cost": acc.terminal_cost,
                    "peak_equity": acc.peak_equity,
                    "max_drawdown": acc.max_drawdown,
                }
            )
        rows.sort(key=lambda row: (-int(row["net_pnl"]), str(row["agent_id"])))
        return rows

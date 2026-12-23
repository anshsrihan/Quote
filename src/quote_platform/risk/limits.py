"""Hard position limits with worst-case non-offsetting pending reservations."""

from dataclasses import dataclass

VALID_DEALER_SIDES = frozenset({"BUY", "SELL"})
VALID_KINDS = frozenset({"RFQ_QUOTE", "EXCHANGE_ORDER"})


def _require_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be a strict int, got {type(value).__name__}: {value!r}")
    return value


def _require_non_empty_str(value: object, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a non-empty str, got {value!r}")
    return value


@dataclass(frozen=True)
class Reservation:
    """Immutable pending exposure reservation for an open quote or exchange order."""

    reservation_id: str
    agent_id: str
    dealer_side: str
    qty: int
    kind: str

    def __post_init__(self) -> None:
        _require_non_empty_str(self.reservation_id, "reservation_id")
        _require_non_empty_str(self.agent_id, "agent_id")
        if self.dealer_side not in VALID_DEALER_SIDES:
            raise ValueError(
                f"dealer_side must be one of {sorted(VALID_DEALER_SIDES)}, got {self.dealer_side!r}"
            )
        qty = _require_int(self.qty, "qty")
        if qty <= 0:
            raise ValueError(f"qty must be positive, got {qty}")
        if self.kind not in VALID_KINDS:
            raise ValueError(f"kind must be one of {sorted(VALID_KINDS)}, got {self.kind!r}")


class RiskManager:
    """Enforces symmetric absolute position limit L with no cross-side netting."""

    def __init__(self, position_limit: int) -> None:
        limit = _require_int(position_limit, "position_limit")
        if limit < 1:
            raise ValueError(f"position_limit must be >= 1, got {limit}")
        self.position_limit = limit
        self._reservations: dict[str, Reservation] = {}

    def pending_totals(self, agent_id: str) -> tuple[int, int]:
        """Return (B_pending, S_pending) without offsetting opposite sides."""
        b_pending = 0
        s_pending = 0
        for res in self._reservations.values():
            if res.agent_id != agent_id:
                continue
            if res.dealer_side == "BUY":
                b_pending += res.qty
            else:
                s_pending += res.qty
        return b_pending, s_pending

    def _pending_excluding(self, agent_id: str, exclude_id: str | None) -> tuple[int, int]:
        b_pending = 0
        s_pending = 0
        for rid, res in self._reservations.items():
            if rid == exclude_id or res.agent_id != agent_id:
                continue
            if res.dealer_side == "BUY":
                b_pending += res.qty
            else:
                s_pending += res.qty
        return b_pending, s_pending

    def can_reserve(
        self,
        agent_id: str,
        current_inventory: int,
        dealer_side: str,
        qty: int,
        *,
        replace_reservation_id: str | None = None,
    ) -> bool:
        """Return True if adding qty on dealer_side stays within [-L, L] worst-case."""
        inv = _require_int(current_inventory, "current_inventory")
        q = _require_int(qty, "qty")
        if q <= 0:
            raise ValueError(f"qty must be positive, got {q}")
        if dealer_side not in VALID_DEALER_SIDES:
            raise ValueError(
                f"dealer_side must be one of {sorted(VALID_DEALER_SIDES)}, got {dealer_side!r}"
            )

        b_pending, s_pending = self._pending_excluding(agent_id, replace_reservation_id)
        if dealer_side == "BUY":
            b_pending += q
        else:
            s_pending += q

        return (inv + b_pending <= self.position_limit) and (
            inv - s_pending >= -self.position_limit
        )

    def reserve(self, reservation: Reservation, current_inventory: int) -> bool:
        """Reserve exposure if within limits; leaves state untouched on rejection."""
        if reservation.reservation_id in self._reservations:
            raise ValueError(f"Duplicate reservation_id: {reservation.reservation_id!r}")
        if not self.can_reserve(
            reservation.agent_id,
            current_inventory,
            reservation.dealer_side,
            reservation.qty,
        ):
            return False
        self._reservations[reservation.reservation_id] = reservation
        return True

    def replace(self, old_id: str, new_res: Reservation, current_inventory: int) -> bool:
        """Atomically replace old_id with new_res; keeps old_id intact if rejected."""
        if new_res.reservation_id != old_id and new_res.reservation_id in self._reservations:
            raise ValueError(f"Duplicate reservation_id: {new_res.reservation_id!r}")
        if not self.can_reserve(
            new_res.agent_id,
            current_inventory,
            new_res.dealer_side,
            new_res.qty,
            replace_reservation_id=old_id,
        ):
            return False
        self._reservations.pop(old_id, None)
        self._reservations[new_res.reservation_id] = new_res
        return True

    def release(self, reservation_id: str) -> Reservation | None:
        """Remove and return a reservation if present."""
        return self._reservations.pop(reservation_id, None)

    def reduce_on_fill(self, reservation_id: str, filled_qty: int) -> None:
        """Atomically reduce reservation qty on fill and remove when it reaches 0."""
        q = _require_int(filled_qty, "filled_qty")
        if q <= 0:
            raise ValueError(f"filled_qty must be positive, got {q}")
        res = self._reservations.get(reservation_id)
        if res is None:
            raise KeyError(f"Unknown reservation_id: {reservation_id!r}")
        if q > res.qty:
            raise ValueError(f"filled_qty ({q}) exceeds reservation qty ({res.qty})")
        remaining = res.qty - q
        if remaining == 0:
            del self._reservations[reservation_id]
        else:
            self._reservations[reservation_id] = Reservation(
                reservation_id=res.reservation_id,
                agent_id=res.agent_id,
                dealer_side=res.dealer_side,
                qty=remaining,
                kind=res.kind,
            )

    def release_all_for_agent(self, agent_id: str | None = None) -> int:
        """Clear reservations for one agent (or all agents if None); return count cleared."""
        if agent_id is None:
            count = len(self._reservations)
            self._reservations.clear()
            return count
        to_remove = [rid for rid, res in self._reservations.items() if res.agent_id == agent_id]
        for rid in to_remove:
            del self._reservations[rid]
        return len(to_remove)

    def utilization(self, agent_id: str, current_inventory: int) -> dict[str, int | float]:
        """Return worst-case exposure metrics and utilization ratio against limit."""
        inv = _require_int(current_inventory, "current_inventory")
        b_pending, s_pending = self.pending_totals(agent_id)
        max_long_exposure = inv + b_pending
        max_short_exposure = inv - s_pending
        worst_abs = max(abs(max_long_exposure), abs(max_short_exposure))
        return {
            "max_long_exposure": max_long_exposure,
            "max_short_exposure": max_short_exposure,
            "b_pending": b_pending,
            "s_pending": s_pending,
            "limit": self.position_limit,
            "ratio": worst_abs / self.position_limit,
        }

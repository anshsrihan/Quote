"""Pure ledger-only deterministic replay from recorded canonical events."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from quote_platform.accounting.ledger import AccountingLedger
from quote_platform.core.config import Round1Config
from quote_platform.core.events import Event
from quote_platform.core.types import EventType


def replay_from_events(
    events: Sequence[Event],
    config: Round1Config,
    agent_ids: Sequence[str],
) -> dict[str, Any]:
    """Reconstruct accounts and leaderboard solely from FILL and SETTLEMENT events."""
    ledger = AccountingLedger(
        agent_ids=agent_ids,
        initial_cash=config.initial_cash,
        tick_value=config.tick_value,
        instrument_id=config.instrument_id,
    )

    seen_fill_ids: set[str] = set()
    fill_count = 0
    settlement_count = 0
    frozen_mid_ticks: int = config.initial_mid_ticks
    current_mid_ticks: int = config.initial_mid_ticks

    for event in events:
        p = event.payload
        if event.event_type in (EventType.MARKET_SNAPSHOT, EventType.MARKET_UPDATE):
            if "mid_ticks" in p:
                current_mid_ticks = int(p["mid_ticks"])
                ledger.update_drawdown(current_mid_ticks)
        elif event.event_type is EventType.FILL:
            fill_id = str(p["fill_id"])
            if fill_id in seen_fill_ids:
                raise ValueError(f"Duplicate fill_id in replay: {fill_id!r}")
            seen_fill_ids.add(fill_id)
            ledger.apply_fill(
                fill_id=fill_id,
                event_ts=event.event_ts,
                venue=str(p["venue"]),
                agent_id=str(p["agent_id"]),
                counterparty=str(p["counterparty"]),
                signed_qty=int(p["signed_qty"]),
                price_ticks=int(p["price_ticks"]),
                fee=int(p["fee"]),
                is_settlement=bool(p.get("is_settlement", False)),
                mark_ticks=current_mid_ticks,
            )
            fill_count += 1
        elif event.event_type is EventType.SETTLEMENT:
            settlement_count += 1
            agent_id = str(p["agent_id"])
            if "frozen_mid_ticks" in p:
                frozen_mid_ticks = int(p["frozen_mid_ticks"])
            acc = ledger.accounts[agent_id]
            signed_qty = int(p.get("signed_qty", 0))
            if signed_qty != 0:
                fill_id = str(p["fill_id"])
                if fill_id in seen_fill_ids:
                    raise ValueError(f"Duplicate fill_id in replay: {fill_id!r}")
                seen_fill_ids.add(fill_id)
                ledger.apply_fill(
                    fill_id=fill_id,
                    event_ts=event.event_ts,
                    venue=str(p.get("venue", "TERMINAL_SETTLEMENT")),
                    agent_id=agent_id,
                    counterparty=str(p.get("counterparty", "TERMINAL_SETTLEMENT")),
                    signed_qty=signed_qty,
                    price_ticks=int(p["price_ticks"]),
                    fee=int(p["fee"]),
                    is_settlement=True,
                    mark_ticks=frozen_mid_ticks,
                )
            if p.get("pre_settlement_pnl") is not None:
                acc.pre_settlement_pnl = int(p["pre_settlement_pnl"])
            if "terminal_cost" in p:
                acc.terminal_cost = int(p["terminal_cost"])
        elif event.event_type is EventType.SESSION_ENDED and "frozen_mid_ticks" in p:
            frozen_mid_ticks = int(p["frozen_mid_ticks"])

    try:
        ledger.verify_invariants()
    except AssertionError as exc:
        raise ValueError(f"Replay invariant violation: {exc}") from exc

    leaderboard = ledger.snapshot(frozen_mid_ticks)
    return {
        "frozen_mid_ticks": frozen_mid_ticks,
        "leaderboard": leaderboard,
        "accounts": {str(row["agent_id"]): row for row in leaderboard},
        "event_count": len(events),
        "fill_count": fill_count,
        "settlement_count": settlement_count,
    }

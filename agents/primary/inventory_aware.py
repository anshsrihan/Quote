from __future__ import annotations

import math
import random
from typing import Any

from quote_platform.core.actions import AgentAction, DeclineRFQ, SubmitIOC, SubmitQuote
from quote_platform.core.events import Event
from quote_platform.core.types import EventType, Side, require_int

from ..base import AgentObservationBatch, TradingAgent


def _parse_rfq_payload(payload: dict[str, Any]) -> tuple[str, Side, int]:
    rfq_id = str(payload["rfq_id"])
    raw_side = payload["client_side"] if "client_side" in payload else payload["side"]
    client_side = Side(raw_side)
    qty = int(payload["qty"])
    return rfq_id, client_side, qty


def _event_matches_action(event: Event, action_id: str) -> bool:
    if event.correlation_id == action_id:
        return True
    payload = event.payload
    return payload.get("action_id") == action_id or payload.get("order_id") == action_id


class Round1PrimaryAgent(TradingAgent):
    """Transparent, non-ML Round 1 inventory-aware market maker with IOC hedging."""

    def __init__(
        self,
        *,
        base_half_spread_ticks: int = 2,
        skew_per_lot_divisor: int = 10,
        hedge_threshold_lots: int = 8,
        hedge_target_lots: int = 2,
        max_exchange_slippage_ticks: int = 0,
        agent_id: str = "round1_primary",
        strategy_name: str = "round1_inventory_aware",
    ) -> None:
        self.base_half_spread_ticks = require_int(
            base_half_spread_ticks,
            "base_half_spread_ticks",
            allow_zero=True,
            allow_negative=False,
        )
        self.skew_per_lot_divisor = require_int(
            skew_per_lot_divisor,
            "skew_per_lot_divisor",
            allow_zero=False,
            allow_negative=False,
        )
        self.hedge_threshold_lots = require_int(
            hedge_threshold_lots,
            "hedge_threshold_lots",
            allow_zero=True,
            allow_negative=False,
        )
        self.hedge_target_lots = require_int(
            hedge_target_lots,
            "hedge_target_lots",
            allow_zero=True,
            allow_negative=False,
        )
        if self.hedge_target_lots > self.hedge_threshold_lots:
            raise ValueError(
                f"hedge_target_lots ({self.hedge_target_lots}) must be <= "
                f"hedge_threshold_lots ({self.hedge_threshold_lots})"
            )
        self.max_exchange_slippage_ticks = require_int(
            max_exchange_slippage_ticks,
            "max_exchange_slippage_ticks",
            allow_zero=True,
            allow_negative=False,
        )
        self.agent_id = agent_id
        self.strategy_name = strategy_name
        self._seq = 0
        self._pending_hedge_action_id: str | None = None
        self._run_id: str = ""
        self._instrument_id: str = ""
        self._config: dict[str, Any] = {}
        self._rng: random.Random | None = None

    def _next_action_id(self) -> str:
        self._seq += 1
        return f"{self.agent_id}-act-{self._seq}"

    def on_session_start(
        self,
        *,
        run_id: str,
        instrument_id: str,
        config: dict[str, Any],
        rng: random.Random,
    ) -> None:
        self._seq = 0
        self._pending_hedge_action_id = None
        self._run_id = run_id
        self._instrument_id = instrument_id
        self._config = dict(config)
        self._rng = rng

    def on_observations(self, batch: AgentObservationBatch) -> list[AgentAction]:
        saw_fill = False
        hedge_clear_types = (
            EventType.ORDER_REJECTED,
            EventType.ORDER_EXPIRED,
            EventType.FILL,
        )

        for event in batch.events:
            if event.event_type is EventType.FILL:
                saw_fill = True
            if (
                self._pending_hedge_action_id is not None
                and event.event_type in hedge_clear_types
                and _event_matches_action(event, self._pending_hedge_action_id)
            ):
                self._pending_hedge_action_id = None

        inventory = batch.inventory
        skew_ticks = math.trunc(inventory / self.skew_per_lot_divisor)
        b_pending = batch.b_pending
        s_pending = batch.s_pending
        actions: list[AgentAction] = []

        for event in batch.events:
            if event.event_type is not EventType.RFQ_OPENED:
                continue

            rfq_id, client_side, qty = _parse_rfq_payload(event.payload)
            if batch.last_mid_ticks is None:
                actions.append(
                    DeclineRFQ(
                        action_id=self._next_action_id(),
                        agent_id=self.agent_id,
                        instrument_id=batch.instrument_id,
                        submitted_ts=batch.decision_ts,
                        rfq_id=rfq_id,
                    )
                )
                continue

            reservation_mid = batch.last_mid_ticks - skew_ticks
            if client_side is Side.BUY:
                # Client buys -> dealer sells
                if inventory - s_pending - qty < -batch.position_limit:
                    actions.append(
                        DeclineRFQ(
                            action_id=self._next_action_id(),
                            agent_id=self.agent_id,
                            instrument_id=batch.instrument_id,
                            submitted_ts=batch.decision_ts,
                            rfq_id=rfq_id,
                        )
                    )
                    continue
                price_ticks = max(1, reservation_mid + self.base_half_spread_ticks)
                s_pending += qty
            else:
                # Client sells -> dealer buys
                if inventory + b_pending + qty > batch.position_limit:
                    actions.append(
                        DeclineRFQ(
                            action_id=self._next_action_id(),
                            agent_id=self.agent_id,
                            instrument_id=batch.instrument_id,
                            submitted_ts=batch.decision_ts,
                            rfq_id=rfq_id,
                        )
                    )
                    continue
                price_ticks = max(1, reservation_mid - self.base_half_spread_ticks)
                b_pending += qty

            actions.append(
                SubmitQuote(
                    action_id=self._next_action_id(),
                    agent_id=self.agent_id,
                    instrument_id=batch.instrument_id,
                    submitted_ts=batch.decision_ts,
                    rfq_id=rfq_id,
                    price_ticks=price_ticks,
                )
            )

        hedge_action = self._maybe_hedge(batch, saw_fill=saw_fill)
        if hedge_action is not None:
            actions.append(hedge_action)

        return actions

    def _maybe_hedge(
        self,
        batch: AgentObservationBatch,
        *,
        saw_fill: bool,
    ) -> SubmitIOC | None:
        if self._pending_hedge_action_id is not None:
            return None

        inventory = batch.inventory
        if not saw_fill and abs(inventory) <= self.hedge_threshold_lots:
            return None

        if inventory > self.hedge_threshold_lots:
            if batch.last_bid_ticks is None or batch.last_bid_depth <= 0:
                return None
            hedge_qty = min(inventory - self.hedge_target_lots, batch.last_bid_depth)
            if hedge_qty <= 0:
                return None
            limit_price = max(1, batch.last_bid_ticks - self.max_exchange_slippage_ticks)
            action_id = self._next_action_id()
            self._pending_hedge_action_id = action_id
            return SubmitIOC(
                action_id=action_id,
                agent_id=self.agent_id,
                instrument_id=batch.instrument_id,
                submitted_ts=batch.decision_ts,
                side=Side.SELL,
                qty=hedge_qty,
                limit_price_ticks=limit_price,
            )

        if inventory < -self.hedge_threshold_lots:
            if batch.last_ask_ticks is None or batch.last_ask_depth <= 0:
                return None
            hedge_qty = min(-inventory - self.hedge_target_lots, batch.last_ask_depth)
            if hedge_qty <= 0:
                return None
            limit_price = max(1, batch.last_ask_ticks + self.max_exchange_slippage_ticks)
            action_id = self._next_action_id()
            self._pending_hedge_action_id = action_id
            return SubmitIOC(
                action_id=action_id,
                agent_id=self.agent_id,
                instrument_id=batch.instrument_id,
                submitted_ts=batch.decision_ts,
                side=Side.BUY,
                qty=hedge_qty,
                limit_price_ticks=limit_price,
            )

        return None

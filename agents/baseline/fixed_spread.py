from __future__ import annotations

import random
from typing import Any

from quote_platform.core.actions import AgentAction, DeclineRFQ, SubmitQuote
from quote_platform.core.types import EventType, Side, require_int

from ..base import AgentObservationBatch, TradingAgent


def _parse_rfq_payload(payload: dict[str, Any]) -> tuple[str, Side, int]:
    rfq_id = str(payload["rfq_id"])
    raw_side = payload["client_side"] if "client_side" in payload else payload["side"]
    client_side = Side(raw_side)
    qty = int(payload["qty"])
    return rfq_id, client_side, qty


class AbstainingAgent(TradingAgent):
    """Control strategy that declines every RFQ without hedging."""

    def __init__(
        self,
        *,
        agent_id: str = "abstainer",
        strategy_name: str = "abstaining",
    ) -> None:
        self.agent_id = agent_id
        self.strategy_name = strategy_name
        self._seq = 0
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
        self._run_id = run_id
        self._instrument_id = instrument_id
        self._config = dict(config)
        self._rng = rng

    def on_observations(self, batch: AgentObservationBatch) -> list[AgentAction]:
        actions: list[AgentAction] = []
        for event in batch.events:
            if event.event_type is not EventType.RFQ_OPENED:
                continue
            rfq_id = str(event.payload["rfq_id"])
            actions.append(
                DeclineRFQ(
                    action_id=self._next_action_id(),
                    agent_id=self.agent_id,
                    instrument_id=batch.instrument_id,
                    submitted_ts=batch.decision_ts,
                    rfq_id=rfq_id,
                )
            )
        return actions


class FixedSpreadAgent(TradingAgent):
    """Pure fixed-spread baseline agent that quotes around observed mid without hedging."""

    def __init__(
        self,
        half_spread_ticks: int = 2,
        *,
        agent_id: str = "fixed_spread",
        strategy_name: str = "fixed_spread",
    ) -> None:
        self.half_spread_ticks = require_int(
            half_spread_ticks,
            "half_spread_ticks",
            allow_zero=True,
            allow_negative=False,
        )
        self.agent_id = agent_id
        self.strategy_name = strategy_name
        self._seq = 0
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
        self._run_id = run_id
        self._instrument_id = instrument_id
        self._config = dict(config)
        self._rng = rng

    def on_observations(self, batch: AgentObservationBatch) -> list[AgentAction]:
        actions: list[AgentAction] = []
        b_pending = batch.b_pending
        s_pending = batch.s_pending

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

            if client_side is Side.BUY:
                # Client buys -> dealer sells
                if batch.inventory - s_pending - qty < -batch.position_limit:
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
                price_ticks = batch.last_mid_ticks + self.half_spread_ticks
                s_pending += qty
            else:
                # Client sells -> dealer buys
                if batch.inventory + b_pending + qty > batch.position_limit:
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
                price_ticks = max(1, batch.last_mid_ticks - self.half_spread_ticks)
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
        return actions

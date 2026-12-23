from __future__ import annotations

import random
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from quote_platform.core.actions import AgentAction
from quote_platform.core.events import Event


@dataclass(frozen=True, slots=True)
class AgentObservationBatch:
    """Strictly causal observation bundle delivered to a trading agent."""

    decision_ts: int
    instrument_id: str
    events: tuple[Event, ...]
    last_mid_ticks: int | None
    last_bid_ticks: int | None
    last_ask_ticks: int | None
    last_bid_depth: int
    last_ask_depth: int
    inventory: int
    cash: int
    position_limit: int
    b_pending: int
    s_pending: int
    action_latency_us: int


class TradingAgent(ABC):
    """Base interface for causal, self-contained Round 1 trading agents."""

    agent_id: str
    strategy_name: str

    @abstractmethod
    def on_session_start(
        self,
        *,
        run_id: str,
        instrument_id: str,
        config: dict[str, Any],
        rng: random.Random,
    ) -> None:
        """Initialize per-session state using only the provided config and RNG stream."""

    @abstractmethod
    def on_observations(self, batch: AgentObservationBatch) -> list[AgentAction]:
        """Process observed events and return actions to submit at batch.decision_ts."""

    def on_session_end(self, summary: dict[str, Any]) -> None:
        """Optional hook called after session finalization."""
        del summary

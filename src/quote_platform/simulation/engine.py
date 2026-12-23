"""Discrete-event simulation, exchange, and RFQ engine for Project QUOTE."""

from __future__ import annotations

import heapq
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from quote_platform.accounting.ledger import AccountingLedger
from quote_platform.core.actions import (
    AgentAction,
    CancelQuote,
    DeclineRFQ,
    ReplaceQuote,
    SubmitIOC,
    SubmitQuote,
)
from quote_platform.core.config import Round1Config
from quote_platform.core.events import Event, canonical_event_hash, encode_js_safe
from quote_platform.core.rng import SeededDomains, tie_break_winner
from quote_platform.core.types import (
    EventPriority,
    EventType,
    RecipientScope,
    RejectionCode,
    RFQState,
    SessionState,
    Side,
    Venue,
)
from quote_platform.risk.limits import Reservation, RiskManager

_ALLOWED_TRANSITIONS: dict[SessionState, frozenset[SessionState]] = {
    SessionState.CREATED: frozenset({SessionState.INITIALIZED}),
    SessionState.INITIALIZED: frozenset({SessionState.RUNNING}),
    SessionState.RUNNING: frozenset({SessionState.CLOSING}),
    SessionState.CLOSING: frozenset({SessionState.SETTLED}),
    SessionState.SETTLED: frozenset({SessionState.FINALIZED}),
    SessionState.FINALIZED: frozenset(),
}


@dataclass(frozen=True)
class AgentObservationBatch:
    """Immutable delayed observation snapshot delivered to a single agent."""

    agent_id: str
    sim_time_us: int
    instrument_id: str
    session_state: SessionState
    events: tuple[Event, ...]
    last_mid_ticks: int
    last_bid_ticks: int
    last_ask_ticks: int
    last_bid_depth: int
    last_ask_depth: int
    inventory: int
    cash: int
    b_pending: int
    s_pending: int
    position_limit: int
    open_rfqs: tuple[dict[str, Any], ...]
    action_latency_us: int = 1

    @property
    def decision_ts(self) -> int:
        return self.sim_time_us


class TradingAgent(Protocol):
    """Protocol implemented by trading agents interacting with the engine."""

    agent_id: str

    def on_observations(self, batch: AgentObservationBatch) -> Sequence[AgentAction]:
        ...

    def on_session_end(self, summary: dict[str, Any]) -> None:
        ...


@dataclass(frozen=True)
class SimulationResult:
    """Final canonical result returned when a simulation reaches FINALIZED."""

    run_id: str
    config_hash: str
    event_hash: str
    event_count: int
    final_mid_ticks: int
    leaderboard: list[dict[str, Any]]
    events: tuple[Event, ...]


@dataclass
class _QuoteRecord:
    quote_id: str
    action_id: str
    agent_id: str
    rfq_id: str
    dealer_side: Side
    qty: int
    price_ticks: int
    accepted_ts: int
    reservation_id: str


@dataclass
class _RFQRecord:
    rfq_id: str
    client_side: Side
    qty: int
    issued_ts: int
    deadline_ts: int
    mid_at_issue: int
    reservation_spread_ticks: int
    reservation_price_ticks: int
    state: RFQState = RFQState.OPEN
    active_quotes: dict[str, _QuoteRecord] = field(default_factory=dict)
    declined_agents: set[str] = field(default_factory=set)
    winner_agent_id: str | None = None
    winning_price_ticks: int | None = None


@dataclass
class _AgentDelayedState:
    last_mid_ticks: int
    last_bid_ticks: int
    last_ask_ticks: int
    last_bid_depth: int
    last_ask_depth: int
    inventory: int
    cash: int
    open_rfqs: dict[str, dict[str, Any]] = field(default_factory=dict)
    active_quotes: dict[str, tuple[str, int]] = field(default_factory=dict)

    @property
    def b_pending(self) -> int:
        return sum(qty for side, qty in self.active_quotes.values() if side == Side.BUY.value)

    @property
    def s_pending(self) -> int:
        return sum(qty for side, qty in self.active_quotes.values() if side == Side.SELL.value)


class QuoteSimulationEngine:
    """Strict discrete-event simulation engine implementing Round 1 rules."""

    def __init__(
        self,
        config: Round1Config,
        agents: Sequence[TradingAgent],
        *,
        run_id: str | None = None,
        exogenous_price_overrides: dict[int, int] | None = None,
        exogenous_rfqs: list[dict[str, Any]] | None = None,
    ) -> None:
        self.config = config
        self.config_hash = config.config_hash()
        self.run_id = run_id or f"run-{self.config_hash[:12]}-{config.master_seed}"

        self._agents: dict[str, TradingAgent] = {}
        for agent in agents:
            aid = agent.agent_id
            if not aid or aid in self._agents:
                raise ValueError(f"Invalid or duplicate agent_id: {aid!r}")
            self._agents[aid] = agent
        self.agent_ids: tuple[str, ...] = tuple(sorted(self._agents.keys()))

        self._exogenous_price_overrides = (
            dict(exogenous_price_overrides) if exogenous_price_overrides is not None else None
        )
        self._exogenous_rfqs = (
            [dict(item) for item in exogenous_rfqs] if exogenous_rfqs is not None else None
        )

        self.rng = SeededDomains(config.master_seed)
        self.ledger = AccountingLedger(
            agent_ids=self.agent_ids,
            initial_cash=config.initial_cash,
            tick_value=config.tick_value,
            instrument_id=config.instrument_id,
        )
        self.risk = RiskManager(config.position_limit)

        self.session_state: SessionState = SessionState.CREATED
        self.sim_time_us: int = 0
        self.mid_ticks: int = config.initial_mid_ticks
        self.bid_ticks: int = config.initial_mid_ticks - config.exchange_half_spread_ticks
        self.ask_ticks: int = config.initial_mid_ticks + config.exchange_half_spread_ticks
        self.bid_depth: int = config.exchange_depth_per_side
        self.ask_depth: int = config.exchange_depth_per_side
        self.frozen_mid_ticks: int | None = None

        self.events: list[Event] = []
        self._recent_fills: list[dict[str, Any]] = []
        self._price_history: list[dict[str, Any]] = []
        self._rfqs: dict[str, _RFQRecord] = {}
        self._rfq_order: list[str] = []
        self._seen_action_ids: set[str] = set()
        self._delayed_state: dict[str, _AgentDelayedState] = {}

        self._queue: list[tuple[int, int, int, str, Any]] = []
        self._next_queue_seq: int = 0
        self._next_event_seq: int = 1
        self._next_rfq_num: int = 1
        self._next_quote_num: int = 1
        self._next_fill_num: int = 1
        self._pending_deliveries: dict[tuple[int, str], list[Event]] = {}
        self._scheduled_decisions: set[tuple[int, str]] = set()
        self._result: SimulationResult | None = None

    def _transition(self, target: SessionState) -> None:
        allowed = _ALLOWED_TRANSITIONS[self.session_state]
        if target not in allowed:
            raise ValueError(
                f"Invalid session state transition: {self.session_state} -> {target}"
            )
        self.session_state = target

    def _schedule(
        self,
        ts: int,
        priority: EventPriority,
        kind: str,
        payload: Any = None,
    ) -> None:
        seq = self._next_queue_seq
        self._next_queue_seq += 1
        heapq.heappush(self._queue, (ts, int(priority), seq, kind, payload))

    def _emit(
        self,
        *,
        event_type: EventType,
        event_ts: int,
        available_ts: int,
        payload: dict[str, Any],
        recipient_id: str | None = None,
        correlation_id: str | None = None,
        deliver: bool = True,
    ) -> Event:
        seq = self._next_event_seq
        self._next_event_seq += 1
        scope = RecipientScope.PRIVATE if recipient_id is not None else RecipientScope.PUBLIC
        event = Event(
            run_id=self.run_id,
            event_id=f"EVT-{seq:08d}",
            sequence=seq,
            event_type=event_type,
            event_ts=event_ts,
            available_ts=available_ts,
            instrument_id=self.config.instrument_id,
            recipient_scope=scope,
            recipient_id=recipient_id,
            correlation_id=correlation_id,
            payload=payload,
        )
        self.events.append(event)

        if deliver and self.session_state is not SessionState.FINALIZED:
            if scope is RecipientScope.PUBLIC:
                for aid in self.agent_ids:
                    self._schedule_delivery(available_ts, aid, event)
            elif recipient_id is not None and recipient_id in self._agents:
                self._schedule_delivery(available_ts, recipient_id, event)

        return event

    def _schedule_delivery(self, available_ts: int, agent_id: str, event: Event) -> None:
        self._schedule(available_ts, EventPriority.DELIVERY, "DELIVERY", (agent_id, event))
        key = (available_ts, agent_id)
        if available_ts < self.config.session_duration_us and key not in self._scheduled_decisions:
            self._scheduled_decisions.add(key)
            self._schedule(available_ts, EventPriority.DECISION, "DECISION", agent_id)

    def _record_price_point(self, ts: int) -> None:
        self._price_history.append(
            {
                "ts": ts,
                "mid_ticks": self.mid_ticks,
                "bid_ticks": self.bid_ticks,
                "ask_ticks": self.ask_ticks,
                "bid_depth": self.bid_depth,
                "ask_depth": self.ask_depth,
            }
        )

    def initialize(self) -> None:
        """Initialize market, agents, and exogenous event schedule."""
        self._transition(SessionState.INITIALIZED)
        cfg = self.config

        if self._exogenous_price_overrides is not None and 0 in self._exogenous_price_overrides:
            self.mid_ticks = int(self._exogenous_price_overrides[0])
        else:
            self.mid_ticks = cfg.initial_mid_ticks
        self.bid_ticks = self.mid_ticks - cfg.exchange_half_spread_ticks
        self.ask_ticks = self.mid_ticks + cfg.exchange_half_spread_ticks
        self.bid_depth = cfg.exchange_depth_per_side
        self.ask_depth = cfg.exchange_depth_per_side
        self.sim_time_us = 0
        self._record_price_point(0)

        for aid in self.agent_ids:
            self._delayed_state[aid] = _AgentDelayedState(
                last_mid_ticks=self.mid_ticks,
                last_bid_ticks=self.bid_ticks,
                last_ask_ticks=self.ask_ticks,
                last_bid_depth=self.bid_depth,
                last_ask_depth=self.ask_depth,
                inventory=0,
                cash=cfg.initial_cash,
            )

        self._emit(
            event_type=EventType.SESSION_STARTED,
            event_ts=0,
            available_ts=0,
            payload={
                "run_id": self.run_id,
                "config_hash": self.config_hash,
                "master_seed": cfg.master_seed,
                "session_duration_us": cfg.session_duration_us,
                "agent_ids": list(self.agent_ids),
            },
        )
        self._emit(
            event_type=EventType.MARKET_SNAPSHOT,
            event_ts=0,
            available_ts=0,
            payload={
                "mid_ticks": self.mid_ticks,
                "bid_ticks": self.bid_ticks,
                "ask_ticks": self.ask_ticks,
                "bid_depth": self.bid_depth,
                "ask_depth": self.ask_depth,
                "reason": "INITIAL_SNAPSHOT",
            },
        )

        # Schedule market updates on grid in (0, T) plus any off-grid overrides.
        update_times: set[int] = set()
        t = cfg.update_interval_us
        while t < cfg.session_duration_us:
            update_times.add(t)
            t += cfg.update_interval_us
        if self._exogenous_price_overrides is not None:
            for override_t in self._exogenous_price_overrides:
                if 0 < override_t < cfg.session_duration_us:
                    update_times.add(override_t)
        for update_t in sorted(update_times):
            self._schedule(update_t, EventPriority.MARKET_UPDATE, "MARKET_UPDATE", None)

        # Schedule RFQ generation.
        if self._exogenous_rfqs is not None:
            for spec in self._exogenous_rfqs:
                issued_ts = int(spec.get("issued_ts", spec.get("event_ts", spec.get("t", 0))))
                ttl_us = int(spec.get("ttl_us", cfg.rfq_ttl_us))
                if 0 <= issued_ts and issued_ts + ttl_us < cfg.session_duration_us:
                    self._schedule(issued_ts, EventPriority.RFQ_OPEN, "RFQ_OPEN", spec)
        else:
            t_rfq = 0
            while t_rfq + cfg.rfq_ttl_us < cfg.session_duration_us:
                self._schedule(t_rfq, EventPriority.RFQ_OPEN, "RFQ_OPEN", None)
                t_rfq += cfg.rfq_interval_us

        # Schedule session close at t = T.
        self._schedule(cfg.session_duration_us, EventPriority.CLOSING, "CLOSING", None)
        self._transition(SessionState.RUNNING)

    def _pop_group_at_ts(self, target_ts: int, priority: EventPriority) -> list[Any]:
        items: list[Any] = []
        target_p = int(priority)
        while self._queue and self._queue[0][0] == target_ts and self._queue[0][1] == target_p:
            _, _, _, _, payload = heapq.heappop(self._queue)
            items.append(payload)
        return items

    def step_event(self) -> bool:
        """Process the next timestamp group in the queue. Returns False when FINALIZED."""
        if self.session_state is SessionState.FINALIZED:
            return False
        if self.session_state is SessionState.CREATED:
            self.initialize()
        if not self._queue:
            return False

        next_ts = self._queue[0][0]
        self.sim_time_us = next_ts

        while self._queue and self._queue[0][0] == next_ts:
            priority_val = self._queue[0][1]
            priority = EventPriority(priority_val)
            if priority is EventPriority.CLOSING:
                heapq.heappop(self._queue)
                self._handle_closing(next_ts)
                # Stop processing remaining post-close queued items at T.
                self._queue.clear()
                return False
            if priority is EventPriority.MARKET_UPDATE:
                self._pop_group_at_ts(next_ts, priority)
                self._handle_market_update(next_ts)
            elif priority is EventPriority.RFQ_OPEN:
                specs = self._pop_group_at_ts(next_ts, priority)
                for spec in specs:
                    self._handle_rfq_open(next_ts, spec)
            elif priority is EventPriority.RFQ_RESOLVE:
                rfq_ids = self._pop_group_at_ts(next_ts, priority)
                for rfq_id in sorted(rfq_ids):
                    self._handle_rfq_resolve(next_ts, rfq_id)
            elif priority is EventPriority.INBOUND_ACTION:
                actions = self._pop_group_at_ts(next_ts, priority)
                self._handle_inbound_actions(next_ts, actions)
            elif priority is EventPriority.DELIVERY:
                deliveries = self._pop_group_at_ts(next_ts, priority)
                for agent_id, event in deliveries:
                    self._handle_delivery(next_ts, agent_id, event)
            elif priority is EventPriority.DECISION:
                agent_ids = self._pop_group_at_ts(next_ts, priority)
                self._handle_decisions(next_ts, sorted(set(agent_ids)))
            else:
                heapq.heappop(self._queue)

        return self.session_state is not SessionState.FINALIZED

    def run_to_completion(self) -> SimulationResult:
        """Initialize (if needed) and run until FINALIZED."""
        if self.session_state is SessionState.CREATED:
            self.initialize()
        while self.step_event():
            pass
        assert self._result is not None
        return self._result

    def _handle_market_update(self, ts: int) -> None:
        cfg = self.config
        if self._exogenous_price_overrides is not None and ts in self._exogenous_price_overrides:
            new_mid = int(self._exogenous_price_overrides[ts])
        else:
            step = self.rng.prices.choice((-1, 0, 0, 1))
            candidate = self.mid_ticks + step
            if candidate < cfg.min_mid_ticks:
                new_mid = 2 * cfg.min_mid_ticks - candidate
            else:
                new_mid = candidate

        self.mid_ticks = new_mid
        self.bid_ticks = new_mid - cfg.exchange_half_spread_ticks
        self.ask_ticks = new_mid + cfg.exchange_half_spread_ticks
        self.bid_depth = cfg.exchange_depth_per_side
        self.ask_depth = cfg.exchange_depth_per_side
        self._record_price_point(ts)
        self.ledger.update_drawdown(self.mid_ticks)

        self._emit(
            event_type=EventType.MARKET_UPDATE,
            event_ts=ts,
            available_ts=ts + cfg.feed_latency_us,
            payload={
                "mid_ticks": self.mid_ticks,
                "bid_ticks": self.bid_ticks,
                "ask_ticks": self.ask_ticks,
                "bid_depth": self.bid_depth,
                "ask_depth": self.ask_depth,
                "reason": "SCHEDULED_UPDATE",
            },
        )

    def _handle_rfq_open(self, ts: int, spec: dict[str, Any] | None) -> None:
        cfg = self.config
        if spec is not None:
            rfq_id = str(spec.get("rfq_id") or f"RFQ-{self._next_rfq_num:06d}")
            self._next_rfq_num += 1
            client_side = Side(spec["client_side"])
            qty = int(spec["qty"])
            ttl_us = int(spec.get("ttl_us", cfg.rfq_ttl_us))
            if "reservation_price_ticks" in spec:
                res_price = int(spec["reservation_price_ticks"])
                res_spread = abs(res_price - self.mid_ticks)
            elif "reservation_spread_ticks" in spec:
                res_spread = int(spec["reservation_spread_ticks"])
                res_price = (
                    self.mid_ticks + res_spread
                    if client_side is Side.BUY
                    else self.mid_ticks - res_spread
                )
            else:
                res_spread = int(self.rng.rfqs.choice(cfg.rfq_reservation_spreads_ticks))
                res_price = (
                    self.mid_ticks + res_spread
                    if client_side is Side.BUY
                    else self.mid_ticks - res_spread
                )
        else:
            if self.rng.rfqs.random() >= cfg.rfq_arrival_prob:
                return
            rfq_id = f"RFQ-{self._next_rfq_num:06d}"
            self._next_rfq_num += 1
            client_side = Side.BUY if self.rng.rfqs.random() < 0.5 else Side.SELL
            qty = self.rng.rfqs.randint(cfg.rfq_min_qty, cfg.rfq_max_qty)
            res_spread = int(self.rng.rfqs.choice(cfg.rfq_reservation_spreads_ticks))
            ttl_us = cfg.rfq_ttl_us
            res_price = (
                self.mid_ticks + res_spread
                if client_side is Side.BUY
                else self.mid_ticks - res_spread
            )

        deadline_ts = ts + ttl_us
        rfq = _RFQRecord(
            rfq_id=rfq_id,
            client_side=client_side,
            qty=qty,
            issued_ts=ts,
            deadline_ts=deadline_ts,
            mid_at_issue=self.mid_ticks,
            reservation_spread_ticks=res_spread,
            reservation_price_ticks=res_price,
        )
        self._rfqs[rfq_id] = rfq
        self._rfq_order.append(rfq_id)
        self._schedule(deadline_ts, EventPriority.RFQ_RESOLVE, "RFQ_RESOLVE", rfq_id)

        self._emit(
            event_type=EventType.RFQ_OPENED,
            event_ts=ts,
            available_ts=ts + cfg.feed_latency_us,
            payload={
                "rfq_id": rfq_id,
                "client_side": client_side.value,
                "dealer_side": client_side.opposite.value,
                "qty": qty,
                "issued_ts": ts,
                "deadline_ts": deadline_ts,
            },
        )

    def _handle_rfq_resolve(self, ts: int, rfq_id: str) -> None:
        rfq = self._rfqs.get(rfq_id)
        if rfq is None or rfq.state is not RFQState.OPEN:
            return

        cfg = self.config
        avail_ts = ts + cfg.feed_latency_us
        quotes = list(rfq.active_quotes.values())

        if rfq.client_side is Side.BUY:
            eligible = [q for q in quotes if q.price_ticks <= rfq.reservation_price_ticks]
            best_price = min((q.price_ticks for q in eligible), default=None)
        else:
            eligible = [q for q in quotes if q.price_ticks >= rfq.reservation_price_ticks]
            best_price = max((q.price_ticks for q in eligible), default=None)

        # Release all active quote reservations atomically before filling winner.
        for q in quotes:
            self.risk.release(q.reservation_id)

        if best_price is not None:
            best_quotes = [q for q in eligible if q.price_ticks == best_price]
            tied_ids = [q.agent_id for q in best_quotes]
            winner_id = (
                tied_ids[0]
                if len(tied_ids) == 1
                else tie_break_winner(cfg.master_seed, rfq.rfq_id, tied_ids)
            )
            winning_quote = rfq.active_quotes[winner_id]
            signed_qty = -rfq.qty if rfq.client_side is Side.BUY else rfq.qty
            fee = rfq.qty * cfg.rfq_fee_per_lot
            fill_id = f"FILL-{self._next_fill_num:06d}"
            self._next_fill_num += 1

            entry = self.ledger.apply_fill(
                fill_id=fill_id,
                event_ts=ts,
                venue=Venue.RFQ.value,
                agent_id=winner_id,
                counterparty="RFQ_CLIENT",
                signed_qty=signed_qty,
                price_ticks=winning_quote.price_ticks,
                fee=fee,
                is_settlement=False,
                mark_ticks=self.mid_ticks,
            )
            acc = self.ledger.accounts[winner_id]
            rfq.state = RFQState.RESOLVED_FILLED
            rfq.winner_agent_id = winner_id
            rfq.winning_price_ticks = winning_quote.price_ticks

            self._emit(
                event_type=EventType.RFQ_CLOSED,
                event_ts=ts,
                available_ts=avail_ts,
                payload={
                    "rfq_id": rfq.rfq_id,
                    "status": RFQState.RESOLVED_FILLED.value,
                    "winner_agent_id": winner_id,
                    "winning_price_ticks": winning_quote.price_ticks,
                    "qty": rfq.qty,
                    "client_side": rfq.client_side.value,
                    "deadline_ts": rfq.deadline_ts,
                },
            )
            fill_payload = {
                "fill_id": entry.fill_id,
                "venue": entry.venue,
                "rfq_id": rfq.rfq_id,
                "agent_id": entry.agent_id,
                "counterparty": entry.counterparty,
                "side": winning_quote.dealer_side.value,
                "signed_qty": entry.signed_qty,
                "qty": abs(entry.signed_qty),
                "price_ticks": entry.price_ticks,
                "tick_value": entry.tick_value,
                "fee": entry.fee,
                "cash_delta": entry.cash_delta,
                "inventory_delta": entry.inventory_delta,
                "is_settlement": False,
                "cash_after": acc.cash,
                "inventory_after": acc.inventory,
            }
            self._emit(
                event_type=EventType.FILL,
                event_ts=ts,
                available_ts=avail_ts,
                recipient_id=winner_id,
                correlation_id=winning_quote.action_id,
                payload=fill_payload,
            )
            self._recent_fills.append(
                {
                    "fill_id": entry.fill_id,
                    "event_ts": ts,
                    "venue": entry.venue,
                    "agent_id": entry.agent_id,
                    "side": winning_quote.dealer_side.value,
                    "qty": abs(entry.signed_qty),
                    "price_ticks": entry.price_ticks,
                    "fee": entry.fee,
                    "rfq_id": rfq.rfq_id,
                }
            )

            for aid in sorted(rfq.active_quotes.keys()):
                q = rfq.active_quotes[aid]
                if aid == winner_id:
                    outcome_payload: dict[str, Any] = {
                        "rfq_id": rfq.rfq_id,
                        "quote_id": q.quote_id,
                        "outcome": "WON",
                        "fill_id": fill_id,
                        "winner_agent_id": winner_id,
                        "winning_price_ticks": winning_quote.price_ticks,
                        "qty": rfq.qty,
                        "fee": fee,
                    }
                else:
                    outcome_payload = {
                        "rfq_id": rfq.rfq_id,
                        "quote_id": q.quote_id,
                        "outcome": "LOST",
                        "winner_agent_id": winner_id,
                        "winning_price_ticks": winning_quote.price_ticks,
                    }
                self._emit(
                    event_type=EventType.RFQ_OUTCOME,
                    event_ts=ts,
                    available_ts=avail_ts,
                    recipient_id=aid,
                    correlation_id=q.action_id,
                    payload=outcome_payload,
                )
        else:
            rfq.state = RFQState.RESOLVED_NO_TRADE
            self._emit(
                event_type=EventType.RFQ_CLOSED,
                event_ts=ts,
                available_ts=avail_ts,
                payload={
                    "rfq_id": rfq.rfq_id,
                    "status": RFQState.RESOLVED_NO_TRADE.value,
                    "winner_agent_id": None,
                    "winning_price_ticks": None,
                    "qty": rfq.qty,
                    "client_side": rfq.client_side.value,
                    "deadline_ts": rfq.deadline_ts,
                },
            )
            for aid in sorted(rfq.active_quotes.keys()):
                q = rfq.active_quotes[aid]
                self._emit(
                    event_type=EventType.RFQ_OUTCOME,
                    event_ts=ts,
                    available_ts=avail_ts,
                    recipient_id=aid,
                    correlation_id=q.action_id,
                    payload={
                        "rfq_id": rfq.rfq_id,
                        "quote_id": q.quote_id,
                        "outcome": "NO_TRADE",
                        "winner_agent_id": None,
                        "winning_price_ticks": None,
                    },
                )

        rfq.active_quotes.clear()

    def _emit_reject(
        self,
        *,
        ts: int,
        action: AgentAction,
        event_type: EventType,
        code: RejectionCode,
        reason: str,
    ) -> None:
        self._emit(
            event_type=event_type,
            event_ts=ts,
            available_ts=ts + self.config.feed_latency_us,
            recipient_id=action.agent_id,
            correlation_id=action.action_id,
            payload={
                "action_id": action.action_id,
                "rfq_id": getattr(action, "rfq_id", None),
                "code": code.value,
                "reason": reason,
            },
        )

    def _handle_inbound_actions(self, ts: int, actions: list[AgentAction]) -> None:
        cfg = self.config
        canonical = sorted(actions, key=lambda a: (a.agent_id, a.action_id))
        valid_iocs: list[SubmitIOC] = []

        for action in canonical:
            if action.agent_id not in self._agents:
                continue
            reject_type = (
                EventType.ORDER_REJECTED
                if isinstance(action, SubmitIOC)
                else EventType.QUOTE_REJECTED
            )
            if ts >= cfg.session_duration_us or self.session_state is not SessionState.RUNNING:
                self._emit_reject(
                    ts=ts,
                    action=action,
                    event_type=reject_type,
                    code=RejectionCode.SESSION_CLOSED,
                    reason="Action arrived at or after session close",
                )
                continue
            if action.action_id in self._seen_action_ids:
                self._emit_reject(
                    ts=ts,
                    action=action,
                    event_type=reject_type,
                    code=RejectionCode.DUPLICATE,
                    reason=f"Duplicate action_id: {action.action_id}",
                )
                continue
            self._seen_action_ids.add(action.action_id)

            if isinstance(action, SubmitIOC):
                valid_iocs.append(action)
            elif isinstance(action, SubmitQuote):
                self._handle_submit_quote(ts, action)
            elif isinstance(action, ReplaceQuote):
                self._handle_replace_quote(ts, action)
            elif isinstance(action, CancelQuote):
                self._handle_cancel_quote(ts, action)
            elif isinstance(action, DeclineRFQ):
                self._handle_decline_rfq(ts, action)

        if valid_iocs:
            if len(valid_iocs) > 1:
                self.rng.exchange_allocation.shuffle(valid_iocs)
            depth_changed = False
            for ioc in valid_iocs:
                if self._handle_submit_ioc(ts, ioc):
                    depth_changed = True
            if depth_changed:
                self._emit(
                    event_type=EventType.MARKET_UPDATE,
                    event_ts=ts,
                    available_ts=ts + cfg.feed_latency_us,
                    payload={
                        "mid_ticks": self.mid_ticks,
                        "bid_ticks": self.bid_ticks,
                        "ask_ticks": self.ask_ticks,
                        "bid_depth": self.bid_depth,
                        "ask_depth": self.ask_depth,
                        "reason": "EXCHANGE_FILL",
                    },
                )

    def _valid_price(self, price_ticks: int) -> bool:
        return self.config.min_price_ticks <= price_ticks <= self.config.max_price_ticks

    def _handle_submit_quote(self, ts: int, action: SubmitQuote) -> None:
        rfq = self._rfqs.get(action.rfq_id)
        if rfq is None:
            self._emit_reject(
                ts=ts,
                action=action,
                event_type=EventType.QUOTE_REJECTED,
                code=RejectionCode.UNKNOWN,
                reason=f"Unknown RFQ: {action.rfq_id}",
            )
            return
        if rfq.state is not RFQState.OPEN or ts >= rfq.deadline_ts:
            self._emit_reject(
                ts=ts,
                action=action,
                event_type=EventType.QUOTE_REJECTED,
                code=RejectionCode.LATE,
                reason="RFQ is closed or deadline reached",
            )
            return
        if action.agent_id in rfq.active_quotes:
            self._emit_reject(
                ts=ts,
                action=action,
                event_type=EventType.QUOTE_REJECTED,
                code=RejectionCode.INVALID,
                reason="Active quote already exists; use ReplaceQuote",
            )
            return
        if not self._valid_price(action.price_ticks):
            self._emit_reject(
                ts=ts,
                action=action,
                event_type=EventType.QUOTE_REJECTED,
                code=RejectionCode.INVALID,
                reason="Quote price out of bounds",
            )
            return

        dealer_side = rfq.client_side.opposite
        res_id = f"RES-{rfq.rfq_id}-{action.agent_id}"
        res = Reservation(
            reservation_id=res_id,
            agent_id=action.agent_id,
            dealer_side=dealer_side.value,
            qty=rfq.qty,
            kind="RFQ_QUOTE",
        )
        inv = self.ledger.accounts[action.agent_id].inventory
        if not self.risk.reserve(res, inv):
            self._emit_reject(
                ts=ts,
                action=action,
                event_type=EventType.QUOTE_REJECTED,
                code=RejectionCode.RISK_REJECTED,
                reason="Quote exceeds position limit with pending exposure",
            )
            return

        quote_id = f"Q-{self._next_quote_num:06d}"
        self._next_quote_num += 1
        rfq.active_quotes[action.agent_id] = _QuoteRecord(
            quote_id=quote_id,
            action_id=action.action_id,
            agent_id=action.agent_id,
            rfq_id=rfq.rfq_id,
            dealer_side=dealer_side,
            qty=rfq.qty,
            price_ticks=action.price_ticks,
            accepted_ts=ts,
            reservation_id=res_id,
        )
        self._emit(
            event_type=EventType.QUOTE_ACCEPTED,
            event_ts=ts,
            available_ts=ts + self.config.feed_latency_us,
            recipient_id=action.agent_id,
            correlation_id=action.action_id,
            payload={
                "quote_id": quote_id,
                "rfq_id": rfq.rfq_id,
                "dealer_side": dealer_side.value,
                "qty": rfq.qty,
                "price_ticks": action.price_ticks,
            },
        )

    def _handle_replace_quote(self, ts: int, action: ReplaceQuote) -> None:
        rfq = self._rfqs.get(action.rfq_id)
        if rfq is None:
            self._emit_reject(
                ts=ts,
                action=action,
                event_type=EventType.QUOTE_REJECTED,
                code=RejectionCode.UNKNOWN,
                reason=f"Unknown RFQ: {action.rfq_id}",
            )
            return
        if rfq.state is not RFQState.OPEN or ts >= rfq.deadline_ts:
            self._emit_reject(
                ts=ts,
                action=action,
                event_type=EventType.QUOTE_REJECTED,
                code=RejectionCode.LATE,
                reason="RFQ is closed or deadline reached",
            )
            return
        old_quote = rfq.active_quotes.get(action.agent_id)
        if old_quote is None:
            self._emit_reject(
                ts=ts,
                action=action,
                event_type=EventType.QUOTE_REJECTED,
                code=RejectionCode.UNKNOWN,
                reason="No active quote to replace",
            )
            return
        if not self._valid_price(action.price_ticks):
            self._emit_reject(
                ts=ts,
                action=action,
                event_type=EventType.QUOTE_REJECTED,
                code=RejectionCode.INVALID,
                reason="Replacement quote price out of bounds",
            )
            return

        new_res = Reservation(
            reservation_id=old_quote.reservation_id,
            agent_id=action.agent_id,
            dealer_side=old_quote.dealer_side.value,
            qty=rfq.qty,
            kind="RFQ_QUOTE",
        )
        inv = self.ledger.accounts[action.agent_id].inventory
        if not self.risk.replace(old_quote.reservation_id, new_res, inv):
            self._emit_reject(
                ts=ts,
                action=action,
                event_type=EventType.QUOTE_REJECTED,
                code=RejectionCode.RISK_REJECTED,
                reason="Replacement quote exceeds position limit",
            )
            return

        quote_id = f"Q-{self._next_quote_num:06d}"
        self._next_quote_num += 1
        rfq.active_quotes[action.agent_id] = _QuoteRecord(
            quote_id=quote_id,
            action_id=action.action_id,
            agent_id=action.agent_id,
            rfq_id=rfq.rfq_id,
            dealer_side=old_quote.dealer_side,
            qty=rfq.qty,
            price_ticks=action.price_ticks,
            accepted_ts=ts,
            reservation_id=old_quote.reservation_id,
        )
        self._emit(
            event_type=EventType.QUOTE_ACCEPTED,
            event_ts=ts,
            available_ts=ts + self.config.feed_latency_us,
            recipient_id=action.agent_id,
            correlation_id=action.action_id,
            payload={
                "quote_id": quote_id,
                "replaced_quote_id": old_quote.quote_id,
                "rfq_id": rfq.rfq_id,
                "dealer_side": old_quote.dealer_side.value,
                "qty": rfq.qty,
                "price_ticks": action.price_ticks,
            },
        )

    def _handle_cancel_quote(self, ts: int, action: CancelQuote) -> None:
        rfq = self._rfqs.get(action.rfq_id)
        if rfq is None:
            self._emit_reject(
                ts=ts,
                action=action,
                event_type=EventType.QUOTE_REJECTED,
                code=RejectionCode.UNKNOWN,
                reason=f"Unknown RFQ: {action.rfq_id}",
            )
            return
        if rfq.state is not RFQState.OPEN or ts >= rfq.deadline_ts:
            self._emit_reject(
                ts=ts,
                action=action,
                event_type=EventType.QUOTE_REJECTED,
                code=RejectionCode.LATE,
                reason="RFQ is closed or deadline reached",
            )
            return
        existing = rfq.active_quotes.pop(action.agent_id, None)
        if existing is None:
            self._emit_reject(
                ts=ts,
                action=action,
                event_type=EventType.QUOTE_REJECTED,
                code=RejectionCode.UNKNOWN,
                reason="No active quote to cancel",
            )
            return
        self.risk.release(existing.reservation_id)
        self._emit(
            event_type=EventType.QUOTE_CANCELLED,
            event_ts=ts,
            available_ts=ts + self.config.feed_latency_us,
            recipient_id=action.agent_id,
            correlation_id=action.action_id,
            payload={
                "quote_id": existing.quote_id,
                "rfq_id": rfq.rfq_id,
            },
        )

    def _handle_decline_rfq(self, ts: int, action: DeclineRFQ) -> None:
        rfq = self._rfqs.get(action.rfq_id)
        if rfq is None or rfq.state is not RFQState.OPEN or ts >= rfq.deadline_ts:
            return
        rfq.declined_agents.add(action.agent_id)

    def _handle_submit_ioc(self, ts: int, action: SubmitIOC) -> bool:
        """Process one IOC order. Returns True if venue displayed depth changed."""
        cfg = self.config
        if not (1 <= action.qty <= cfg.max_order_qty) or not self._valid_price(
            action.limit_price_ticks
        ):
            self._emit_reject(
                ts=ts,
                action=action,
                event_type=EventType.ORDER_REJECTED,
                code=RejectionCode.INVALID,
                reason="IOC qty or limit price out of bounds",
            )
            return False

        res_id = f"RES-IOC-{action.action_id}"
        res = Reservation(
            reservation_id=res_id,
            agent_id=action.agent_id,
            dealer_side=action.side.value,
            qty=action.qty,
            kind="EXCHANGE_ORDER",
        )
        inv = self.ledger.accounts[action.agent_id].inventory
        if not self.risk.reserve(res, inv):
            self._emit_reject(
                ts=ts,
                action=action,
                event_type=EventType.ORDER_REJECTED,
                code=RejectionCode.RISK_REJECTED,
                reason="IOC exceeds position limit with pending exposure",
            )
            return False

        if action.side is Side.BUY:
            marketable = action.limit_price_ticks >= self.ask_ticks and self.ask_depth > 0
            fill_price = self.ask_ticks
            fill_qty = min(action.qty, self.ask_depth) if marketable else 0
        else:
            marketable = action.limit_price_ticks <= self.bid_ticks and self.bid_depth > 0
            fill_price = self.bid_ticks
            fill_qty = min(action.qty, self.bid_depth) if marketable else 0

        if not marketable or fill_qty == 0:
            self.risk.release(res_id)
            self._emit_reject(
                ts=ts,
                action=action,
                event_type=EventType.ORDER_REJECTED,
                code=RejectionCode.NONMARKETABLE,
                reason="IOC is not marketable against current venue book",
            )
            return False

        avail_ts = ts + cfg.feed_latency_us
        self._emit(
            event_type=EventType.ORDER_ACCEPTED,
            event_ts=ts,
            available_ts=avail_ts,
            recipient_id=action.agent_id,
            correlation_id=action.action_id,
            payload={
                "action_id": action.action_id,
                "side": action.side.value,
                "qty": action.qty,
                "limit_price_ticks": action.limit_price_ticks,
            },
        )

        if action.side is Side.BUY:
            self.ask_depth -= fill_qty
            signed_qty = fill_qty
        else:
            self.bid_depth -= fill_qty
            signed_qty = -fill_qty

        fee = fill_qty * cfg.exchange_fee_per_lot
        fill_id = f"FILL-{self._next_fill_num:06d}"
        self._next_fill_num += 1
        entry = self.ledger.apply_fill(
            fill_id=fill_id,
            event_ts=ts,
            venue=Venue.EXCHANGE.value,
            agent_id=action.agent_id,
            counterparty="EXCHANGE",
            signed_qty=signed_qty,
            price_ticks=fill_price,
            fee=fee,
            is_settlement=False,
            mark_ticks=self.mid_ticks,
        )
        acc = self.ledger.accounts[action.agent_id]
        self.risk.release(res_id)

        self._emit(
            event_type=EventType.FILL,
            event_ts=ts,
            available_ts=avail_ts,
            recipient_id=action.agent_id,
            correlation_id=action.action_id,
            payload={
                "fill_id": entry.fill_id,
                "venue": entry.venue,
                "agent_id": entry.agent_id,
                "counterparty": entry.counterparty,
                "side": action.side.value,
                "signed_qty": entry.signed_qty,
                "qty": fill_qty,
                "price_ticks": entry.price_ticks,
                "tick_value": entry.tick_value,
                "fee": entry.fee,
                "cash_delta": entry.cash_delta,
                "inventory_delta": entry.inventory_delta,
                "is_settlement": False,
                "cash_after": acc.cash,
                "inventory_after": acc.inventory,
            },
        )
        self._recent_fills.append(
            {
                "fill_id": entry.fill_id,
                "event_ts": ts,
                "venue": entry.venue,
                "agent_id": entry.agent_id,
                "side": action.side.value,
                "qty": fill_qty,
                "price_ticks": entry.price_ticks,
                "fee": entry.fee,
                "rfq_id": None,
            }
        )

        residual = action.qty - fill_qty
        if residual > 0:
            self._emit(
                event_type=EventType.ORDER_EXPIRED,
                event_ts=ts,
                available_ts=avail_ts,
                recipient_id=action.agent_id,
                correlation_id=action.action_id,
                payload={
                    "action_id": action.action_id,
                    "expired_qty": residual,
                    "filled_qty": fill_qty,
                },
            )

        return True

    def _handle_delivery(self, ts: int, agent_id: str, event: Event) -> None:
        state = self._delayed_state[agent_id]
        p = event.payload
        et = event.event_type

        if et in (EventType.MARKET_SNAPSHOT, EventType.MARKET_UPDATE):
            state.last_mid_ticks = int(p["mid_ticks"])
            state.last_bid_ticks = int(p["bid_ticks"])
            state.last_ask_ticks = int(p["ask_ticks"])
            state.last_bid_depth = int(p["bid_depth"])
            state.last_ask_depth = int(p["ask_depth"])
        elif et is EventType.RFQ_OPENED:
            state.open_rfqs[p["rfq_id"]] = dict(p)
        elif et is EventType.RFQ_CLOSED:
            rfq_id = p["rfq_id"]
            state.open_rfqs.pop(rfq_id, None)
            state.active_quotes.pop(rfq_id, None)
        elif et is EventType.QUOTE_ACCEPTED:
            state.active_quotes[p["rfq_id"]] = (p["dealer_side"], int(p["qty"]))
        elif et in (EventType.QUOTE_CANCELLED, EventType.QUOTE_EXPIRED, EventType.RFQ_OUTCOME):
            rfq_id = p.get("rfq_id")
            if rfq_id is not None:
                state.active_quotes.pop(rfq_id, None)
        elif et in (EventType.FILL, EventType.SETTLEMENT):
            if "cash_after" in p and "inventory_after" in p:
                state.cash = int(p["cash_after"])
                state.inventory = int(p["inventory_after"])
            else:
                state.cash += int(p.get("cash_delta", 0))
                state.inventory += int(p.get("inventory_delta", 0))

        self._pending_deliveries.setdefault((ts, agent_id), []).append(event)

    def _handle_decisions(self, ts: int, agent_ids: list[str]) -> None:
        if self.session_state is not SessionState.RUNNING:
            return

        collected: list[AgentAction] = []
        for aid in agent_ids:
            delivered = tuple(self._pending_deliveries.pop((ts, aid), []))
            state = self._delayed_state[aid]
            batch = AgentObservationBatch(
                agent_id=aid,
                sim_time_us=ts,
                instrument_id=self.config.instrument_id,
                session_state=self.session_state,
                events=delivered,
                last_mid_ticks=state.last_mid_ticks,
                last_bid_ticks=state.last_bid_ticks,
                last_ask_ticks=state.last_ask_ticks,
                last_bid_depth=state.last_bid_depth,
                last_ask_depth=state.last_ask_depth,
                inventory=state.inventory,
                cash=state.cash,
                b_pending=state.b_pending,
                s_pending=state.s_pending,
                position_limit=self.config.position_limit,
                open_rfqs=tuple(dict(v) for v in state.open_rfqs.values()),
                action_latency_us=self.config.action_latency_us,
            )
            returned = list(self._agents[aid].on_observations(batch))
            if len(returned) > self.config.max_actions_per_batch:
                raise ValueError(
                    f"Agent {aid!r} returned {len(returned)} actions, "
                    f"exceeding max_actions_per_batch={self.config.max_actions_per_batch}"
                )
            collected.extend(returned)

        arrival_ts = ts + self.config.action_latency_us
        for action in collected:
            self._schedule(arrival_ts, EventPriority.INBOUND_ACTION, "INBOUND_ACTION", action)

    def _handle_closing(self, ts: int) -> None:
        cfg = self.config
        self.frozen_mid_ticks = self.mid_ticks
        self._transition(SessionState.CLOSING)

        # Cancel all open RFQs and release reservations atomically.
        for rfq_id in self._rfq_order:
            rfq = self._rfqs[rfq_id]
            if rfq.state is not RFQState.OPEN:
                continue
            for q in rfq.active_quotes.values():
                self.risk.release(q.reservation_id)
            rfq.active_quotes.clear()
            rfq.state = RFQState.CANCELLED_AT_CLOSE
            self._emit(
                event_type=EventType.RFQ_CLOSED,
                event_ts=ts,
                available_ts=ts,
                deliver=False,
                payload={
                    "rfq_id": rfq.rfq_id,
                    "status": RFQState.CANCELLED_AT_CLOSE.value,
                    "winner_agent_id": None,
                    "winning_price_ticks": None,
                    "qty": rfq.qty,
                    "client_side": rfq.client_side.value,
                    "deadline_ts": rfq.deadline_ts,
                },
            )

        self.risk.release_all_for_agent(None)
        self._transition(SessionState.SETTLED)

        # Terminal settlement for every agent.
        for aid in self.agent_ids:
            fill_id = f"SETTLE-{aid}"
            entry = self.ledger.settle_agent(
                fill_id=fill_id,
                event_ts=ts,
                agent_id=aid,
                frozen_mid_ticks=self.frozen_mid_ticks,
                terminal_half_spread_ticks=cfg.terminal_half_spread_ticks,
                terminal_fee_per_lot=cfg.terminal_fee_per_lot,
            )
            acc = self.ledger.accounts[aid]
            self._emit(
                event_type=EventType.SETTLEMENT,
                event_ts=ts,
                available_ts=ts,
                recipient_id=aid,
                deliver=False,
                payload={
                    "fill_id": entry.fill_id if entry is not None else fill_id,
                    "agent_id": aid,
                    "venue": Venue.TERMINAL_SETTLEMENT.value,
                    "counterparty": Venue.TERMINAL_SETTLEMENT.value,
                    "frozen_mid_ticks": self.frozen_mid_ticks,
                    "terminal_half_spread_ticks": cfg.terminal_half_spread_ticks,
                    "terminal_fee_per_lot": cfg.terminal_fee_per_lot,
                    "pre_settlement_pnl": acc.pre_settlement_pnl,
                    "terminal_cost": acc.terminal_cost,
                    "signed_qty": entry.signed_qty if entry is not None else 0,
                    "price_ticks": (
                        entry.price_ticks if entry is not None else self.frozen_mid_ticks
                    ),
                    "tick_value": cfg.tick_value,
                    "fee": entry.fee if entry is not None else 0,
                    "cash_delta": entry.cash_delta if entry is not None else 0,
                    "inventory_delta": entry.inventory_delta if entry is not None else 0,
                    "cash_after": acc.cash,
                    "inventory_after": acc.inventory,
                    "net_pnl": acc.cash - acc.initial_cash,
                    "is_settlement": True,
                },
            )

        leaderboard = self.ledger.snapshot(self.frozen_mid_ticks)
        self._emit(
            event_type=EventType.SESSION_ENDED,
            event_ts=ts,
            available_ts=ts,
            deliver=False,
            payload={
                "frozen_mid_ticks": self.frozen_mid_ticks,
                "leaderboard": leaderboard,
            },
        )
        self.ledger.verify_invariants()
        self._transition(SessionState.FINALIZED)

        event_hash = self.canonical_hash()
        self._result = SimulationResult(
            run_id=self.run_id,
            config_hash=self.config_hash,
            event_hash=event_hash,
            event_count=len(self.events),
            final_mid_ticks=self.frozen_mid_ticks,
            leaderboard=leaderboard,
            events=tuple(self.events),
        )

        summary: dict[str, Any] = {
            "run_id": self.run_id,
            "config_hash": self.config_hash,
            "event_hash": event_hash,
            "final_mid_ticks": self.frozen_mid_ticks,
            "leaderboard": leaderboard,
        }
        for aid in self.agent_ids:
            self._agents[aid].on_session_end(summary)

    def canonical_hash(self) -> str:
        """Return SHA-256 canonical event hash."""
        return canonical_event_hash(self.events)

    def get_ui_snapshot(
        self,
        replay_mode: bool = False,
        speed: float = 1.0,
    ) -> dict[str, Any]:
        """Return a JSON-safe snapshot matching Agent H's frontend contract."""
        mark = self.frozen_mid_ticks if self.frozen_mid_ticks is not None else self.mid_ticks
        leaderboard = self.ledger.snapshot(mark)
        participants: list[dict[str, Any]] = []
        for aid in self.agent_ids:
            acc = self.ledger.accounts[aid]
            util = self.risk.utilization(aid, acc.inventory)
            participants.append(
                {
                    "agent_id": aid,
                    "cash": acc.cash,
                    "inventory": acc.inventory,
                    "net_pnl": self.ledger.net_pnl(aid, mark),
                    "equity": self.ledger.equity(aid, mark),
                    "fees_paid": acc.fees_paid,
                    "client_volume": acc.client_volume,
                    "rfq_wins": acc.rfq_wins,
                    "exchange_fills": acc.exchange_fills,
                    "max_drawdown": acc.max_drawdown,
                    "b_pending": util["b_pending"],
                    "s_pending": util["s_pending"],
                    "utilization_ratio": util["ratio"],
                }
            )

        active_rfq: dict[str, Any] | None = None
        for rfq_id in reversed(self._rfq_order):
            rfq = self._rfqs[rfq_id]
            if rfq.state is RFQState.OPEN:
                active_rfq = {
                    "rfq_id": rfq.rfq_id,
                    "client_side": rfq.client_side.value,
                    "dealer_side": rfq.client_side.opposite.value,
                    "qty": rfq.qty,
                    "issued_ts": rfq.issued_ts,
                    "deadline_ts": rfq.deadline_ts,
                    "status": rfq.state.value,
                    "quote_count": len(rfq.active_quotes),
                }
                break

        recent_rfqs = [
            {
                "rfq_id": self._rfqs[rid].rfq_id,
                "client_side": self._rfqs[rid].client_side.value,
                "qty": self._rfqs[rid].qty,
                "issued_ts": self._rfqs[rid].issued_ts,
                "deadline_ts": self._rfqs[rid].deadline_ts,
                "status": self._rfqs[rid].state.value,
                "winner_agent_id": self._rfqs[rid].winner_agent_id,
                "winning_price_ticks": self._rfqs[rid].winning_price_ticks,
            }
            for rid in self._rfq_order[-20:]
        ]

        raw = {
            "run_id": self.run_id,
            "session_state": self.session_state.value,
            "sim_time_us": self.sim_time_us,
            "instrument_id": self.config.instrument_id,
            "market": {
                "mid_ticks": self.mid_ticks,
                "bid_ticks": self.bid_ticks,
                "ask_ticks": self.ask_ticks,
                "bid_depth": self.bid_depth,
                "ask_depth": self.ask_depth,
            },
            "active_rfq": active_rfq,
            "recent_rfqs": recent_rfqs,
            "participants": participants,
            "leaderboard": leaderboard,
            "recent_fills": self._recent_fills[-30:],
            "price_history": self._price_history[-200:],
            "last_sequence": self.events[-1].sequence if self.events else 0,
            "replay_mode": replay_mode,
            "speed": speed,
            "seed": self.config.master_seed,
            "config_hash": self.config_hash,
        }
        return encode_js_safe(raw)

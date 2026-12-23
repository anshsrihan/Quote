from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from quote_platform.accounting.ledger import AccountingLedger
from quote_platform.core.actions import (
    AgentAction,
    CancelQuote,
    ReplaceQuote,
    SubmitIOC,
    SubmitQuote,
)
from quote_platform.core.config import Round1Config
from quote_platform.core.rng import tie_break_winner
from quote_platform.core.types import EventPriority, EventType, RejectionCode, RFQState, Side
from quote_platform.risk.limits import Reservation, RiskManager
from quote_platform.simulation.engine import AgentObservationBatch, QuoteSimulationEngine


class _ScriptedAgent:
    """Minimal agent conforming to QuoteSimulationEngine's TradingAgent protocol."""

    def __init__(
        self,
        agent_id: str,
        fn: Callable[[AgentObservationBatch], list[AgentAction]] | None = None,
    ) -> None:
        self.agent_id = agent_id
        self._fn = fn or (lambda _batch: [])
        self.batches: list[AgentObservationBatch] = []
        self.summary: dict[str, Any] | None = None

    def on_observations(self, batch: AgentObservationBatch) -> list[AgentAction]:
        self.batches.append(batch)
        return self._fn(batch)

    def on_session_end(self, summary: dict[str, Any]) -> None:
        self.summary = summary


def _base_config(**overrides: Any) -> Round1Config:
    params: dict[str, Any] = {
        "initial_mid_ticks": 100,
        "min_mid_ticks": 10,
        "update_interval_us": 1000,
        "exchange_half_spread_ticks": 2,
        "exchange_depth_per_side": 5,
        "session_duration_us": 2000,
        "rfq_ttl_us": 100,
        "tick_value": 10,
        "initial_cash": 10_000,
        "position_limit": 10,
        "max_order_qty": 20,
        "exchange_fee_per_lot": 3,
        "rfq_fee_per_lot": 2,
        "terminal_half_spread_ticks": 2,
        "terminal_fee_per_lot": 5,
        "action_latency_us": 10,
        "feed_latency_us": 5,
        "master_seed": 7,
    }
    params.update(overrides)
    return Round1Config(**params)


def test_codex_worked_example() -> None:
    """Buy 3 lots @ 100 ticks, sell 3 lots @ 104 ticks, V=10, fee=2/fill => I=0, net_pnl=116."""
    ledger = AccountingLedger(["d1"], initial_cash=10_000, tick_value=10, instrument_id="SIM_EQ_01")
    ledger.apply_fill(
        fill_id="F1",
        event_ts=1,
        venue="RFQ",
        agent_id="d1",
        counterparty="RFQ_CLIENT",
        signed_qty=3,
        price_ticks=100,
        fee=2,
    )
    ledger.apply_fill(
        fill_id="F2",
        event_ts=2,
        venue="RFQ",
        agent_id="d1",
        counterparty="RFQ_CLIENT",
        signed_qty=-3,
        price_ticks=104,
        fee=2,
    )
    ledger.verify_invariants()
    assert ledger.accounts["d1"].inventory == 0
    assert ledger.net_pnl("d1", mark_ticks=102) == 116
    assert ledger.accounts["d1"].cash == 10_116


def test_01_client_buy_filled_dealer_sells() -> None:
    def act(b: AgentObservationBatch) -> list[AgentAction]:
        return [
            SubmitQuote(
                action_id="q1",
                agent_id="a1",
                instrument_id=b.instrument_id,
                submitted_ts=b.sim_time_us,
                rfq_id=ev.payload["rfq_id"],
                price_ticks=101,
            )
            for ev in b.events
            if ev.event_type is EventType.RFQ_OPENED
        ]

    cfg = _base_config()
    rfqs = [
        {
            "rfq_id": "RFQ-BUY",
            "client_side": "BUY",
            "qty": 3,
            "issued_ts": 0,
            "ttl_us": 100,
            "reservation_price_ticks": 102,
        }
    ]
    eng = QuoteSimulationEngine(
        cfg,
        [_ScriptedAgent("a1", act)],
        exogenous_price_overrides={0: 100, 1000: 100},
        exogenous_rfqs=rfqs,
    )
    eng.run_to_completion()
    fills = [e for e in eng.events if e.event_type is EventType.FILL]
    assert len(fills) == 1
    assert fills[0].payload["signed_qty"] == -3
    assert fills[0].payload["price_ticks"] == 101
    assert fills[0].payload["fee"] == 6  # 3 * 2
    assert eng.ledger.accounts["a1"].pre_settlement_pnl == 3 * 10 - 6


def test_02_client_sell_filled_dealer_buys() -> None:
    def act(b: AgentObservationBatch) -> list[AgentAction]:
        return [
            SubmitQuote(
                action_id="q1",
                agent_id="a1",
                instrument_id=b.instrument_id,
                submitted_ts=b.sim_time_us,
                rfq_id=ev.payload["rfq_id"],
                price_ticks=99,
            )
            for ev in b.events
            if ev.event_type is EventType.RFQ_OPENED
        ]

    cfg = _base_config()
    rfqs = [
        {
            "rfq_id": "RFQ-SELL",
            "client_side": "SELL",
            "qty": 4,
            "issued_ts": 0,
            "ttl_us": 100,
            "reservation_price_ticks": 98,
        }
    ]
    eng = QuoteSimulationEngine(
        cfg,
        [_ScriptedAgent("a1", act)],
        exogenous_price_overrides={0: 100, 1000: 100},
        exogenous_rfqs=rfqs,
    )
    eng.run_to_completion()
    fills = [e for e in eng.events if e.event_type is EventType.FILL]
    assert len(fills) == 1
    assert fills[0].payload["signed_qty"] == 4
    assert fills[0].payload["price_ticks"] == 99
    assert fills[0].payload["fee"] == 8  # 4 * 2
    assert eng.ledger.accounts["a1"].pre_settlement_pnl == 4 * 10 - 8


def test_03_equal_price_tie_deterministic_winner() -> None:
    def make_quoter(aid: str) -> Callable[[AgentObservationBatch], list[AgentAction]]:
        def fn(b: AgentObservationBatch) -> list[AgentAction]:
            return [
                SubmitQuote(
                    action_id=f"{aid}-q1",
                    agent_id=aid,
                    instrument_id=b.instrument_id,
                    submitted_ts=b.sim_time_us,
                    rfq_id=ev.payload["rfq_id"],
                    price_ticks=101,
                )
                for ev in b.events
                if ev.event_type is EventType.RFQ_OPENED
            ]

        return fn

    cfg = _base_config(master_seed=99)
    rfqs = [
        {
            "rfq_id": "RFQ-TIE",
            "client_side": "BUY",
            "qty": 2,
            "issued_ts": 0,
            "ttl_us": 100,
            "reservation_price_ticks": 102,
        }
    ]
    expected_winner = tie_break_winner(99, "RFQ-TIE", ["a1", "a2"])
    eng = QuoteSimulationEngine(
        cfg,
        [_ScriptedAgent("a2", make_quoter("a2")), _ScriptedAgent("a1", make_quoter("a1"))],
        exogenous_price_overrides={0: 100, 1000: 100},
        exogenous_rfqs=rfqs,
    )
    eng.run_to_completion()
    closed = [
        e
        for e in eng.events
        if e.event_type is EventType.RFQ_CLOSED and e.payload["rfq_id"] == "RFQ-TIE"
    ]
    assert len(closed) == 1
    assert closed[0].payload["status"] == RFQState.RESOLVED_FILLED.value
    assert closed[0].payload["winner_agent_id"] == expected_winner


def test_04_no_trade_auction_outside_reservation() -> None:
    def act(b: AgentObservationBatch) -> list[AgentAction]:
        return [
            SubmitQuote(
                action_id="q1",
                agent_id="a1",
                instrument_id=b.instrument_id,
                submitted_ts=b.sim_time_us,
                rfq_id=ev.payload["rfq_id"],
                price_ticks=105,
            )
            for ev in b.events
            if ev.event_type is EventType.RFQ_OPENED
        ]

    cfg = _base_config()
    rfqs = [
        {
            "rfq_id": "RFQ-NT",
            "client_side": "BUY",
            "qty": 2,
            "issued_ts": 0,
            "ttl_us": 100,
            "reservation_price_ticks": 102,
        }
    ]
    eng = QuoteSimulationEngine(
        cfg,
        [_ScriptedAgent("a1", act)],
        exogenous_price_overrides={0: 100, 1000: 100},
        exogenous_rfqs=rfqs,
    )
    eng.run_to_completion()
    fills = [e for e in eng.events if e.event_type is EventType.FILL]
    assert fills == []
    closed = [e for e in eng.events if e.event_type is EventType.RFQ_CLOSED]
    assert closed[0].payload["status"] == RFQState.RESOLVED_NO_TRADE.value


@pytest.mark.parametrize(
    ("arrival_ts", "expected_event_type", "expected_code"),
    [
        (99, EventType.QUOTE_ACCEPTED, None),  # 06: D - 1 accepted
        (100, EventType.QUOTE_REJECTED, RejectionCode.LATE.value),  # 05: D rejected LATE
        (101, EventType.QUOTE_REJECTED, RejectionCode.LATE.value),  # 07: D + 1 rejected LATE
    ],
)
def test_05_06_07_deadline_arrival_boundaries(
    arrival_ts: int,
    expected_event_type: EventType,
    expected_code: str | None,
) -> None:
    cfg = _base_config()
    rfqs = [
        {
            "rfq_id": "RFQ-DL",
            "client_side": "BUY",
            "qty": 1,
            "issued_ts": 0,
            "ttl_us": 100,
            "reservation_price_ticks": 105,
        }
    ]
    eng = QuoteSimulationEngine(
        cfg,
        [_ScriptedAgent("a1")],
        exogenous_price_overrides={0: 100, 1000: 100},
        exogenous_rfqs=rfqs,
    )
    eng.initialize()
    eng._schedule(
        arrival_ts,
        EventPriority.INBOUND_ACTION,
        "INBOUND_ACTION",
        SubmitQuote(
            action_id=f"q-{arrival_ts}",
            agent_id="a1",
            instrument_id=cfg.instrument_id,
            submitted_ts=arrival_ts - 1,
            rfq_id="RFQ-DL",
            price_ticks=101,
        ),
    )
    eng.run_to_completion()
    responses = [
        e
        for e in eng.events
        if e.event_type in (EventType.QUOTE_ACCEPTED, EventType.QUOTE_REJECTED)
    ]
    assert len(responses) == 1
    assert responses[0].event_type is expected_event_type
    if expected_code is not None:
        assert responses[0].payload["code"] == expected_code


def test_08_quote_replacement_accepted_atomic_swap() -> None:
    cfg = _base_config()
    rfqs = [
        {
            "rfq_id": "RFQ-REP",
            "client_side": "BUY",
            "qty": 2,
            "issued_ts": 0,
            "ttl_us": 100,
            "reservation_price_ticks": 105,
        }
    ]
    eng = QuoteSimulationEngine(
        cfg,
        [_ScriptedAgent("a1")],
        exogenous_price_overrides={0: 100, 1000: 100},
        exogenous_rfqs=rfqs,
    )
    eng.initialize()
    eng._schedule(
        20,
        EventPriority.INBOUND_ACTION,
        "INBOUND_ACTION",
        SubmitQuote(
            action_id="q1",
            agent_id="a1",
            instrument_id=cfg.instrument_id,
            submitted_ts=10,
            rfq_id="RFQ-REP",
            price_ticks=103,
        ),
    )
    eng._schedule(
        40,
        EventPriority.INBOUND_ACTION,
        "INBOUND_ACTION",
        ReplaceQuote(
            action_id="q2",
            agent_id="a1",
            instrument_id=cfg.instrument_id,
            submitted_ts=30,
            rfq_id="RFQ-REP",
            price_ticks=101,
        ),
    )
    eng.run_to_completion()
    fills = [e for e in eng.events if e.event_type is EventType.FILL]
    assert len(fills) == 1
    assert fills[0].payload["price_ticks"] == 101


def test_09_quote_replacement_rejected_preserves_existing_quote_and_reservation() -> None:
    cfg = _base_config(max_price_ticks=200)
    rfqs = [
        {
            "rfq_id": "RFQ-REPR",
            "client_side": "BUY",
            "qty": 3,
            "issued_ts": 0,
            "ttl_us": 100,
            "reservation_price_ticks": 105,
        }
    ]
    eng = QuoteSimulationEngine(
        cfg,
        [_ScriptedAgent("a1")],
        exogenous_price_overrides={0: 100, 1000: 100},
        exogenous_rfqs=rfqs,
    )
    eng.initialize()
    eng._schedule(
        20,
        EventPriority.INBOUND_ACTION,
        "INBOUND_ACTION",
        SubmitQuote(
            action_id="q1",
            agent_id="a1",
            instrument_id=cfg.instrument_id,
            submitted_ts=10,
            rfq_id="RFQ-REPR",
            price_ticks=102,
        ),
    )
    # Invalid price > max_price_ticks -> rejected; original quote at 102 must remain live!
    eng._schedule(
        40,
        EventPriority.INBOUND_ACTION,
        "INBOUND_ACTION",
        ReplaceQuote(
            action_id="q2",
            agent_id="a1",
            instrument_id=cfg.instrument_id,
            submitted_ts=30,
            rfq_id="RFQ-REPR",
            price_ticks=999,
        ),
    )
    eng.run_to_completion()
    rejects = [e for e in eng.events if e.event_type is EventType.QUOTE_REJECTED]
    assert len(rejects) == 1
    assert rejects[0].payload["code"] == RejectionCode.INVALID.value
    fills = [e for e in eng.events if e.event_type is EventType.FILL]
    assert len(fills) == 1
    assert fills[0].payload["price_ticks"] == 102


def test_10_cancellation_latency_does_not_prematurely_release_capacity() -> None:
    cfg = _base_config(position_limit=5, action_latency_us=20)
    rfqs = [
        {
            "rfq_id": "RFQ-1",
            "client_side": "BUY",
            "qty": 5,
            "issued_ts": 0,
            "ttl_us": 200,
            "reservation_price_ticks": 105,
        },
        {
            "rfq_id": "RFQ-2",
            "client_side": "BUY",
            "qty": 1,
            "issued_ts": 0,
            "ttl_us": 200,
            "reservation_price_ticks": 105,
        },
    ]
    eng = QuoteSimulationEngine(
        cfg,
        [_ScriptedAgent("a1")],
        exogenous_price_overrides={0: 100, 1000: 100},
        exogenous_rfqs=rfqs,
    )
    eng.initialize()
    # Accept 5-lot quote at t=20 (consumes full SELL capacity of 5).
    eng._schedule(
        20,
        EventPriority.INBOUND_ACTION,
        "INBOUND_ACTION",
        SubmitQuote(
            action_id="q1",
            agent_id="a1",
            instrument_id=cfg.instrument_id,
            submitted_ts=0,
            rfq_id="RFQ-1",
            price_ticks=101,
        ),
    )
    # Submit cancel at t=30 (arrives at t=50), try new quote arriving at t=40 (before cancel!).
    eng._schedule(
        50,
        EventPriority.INBOUND_ACTION,
        "INBOUND_ACTION",
        CancelQuote(
            action_id="c1",
            agent_id="a1",
            instrument_id=cfg.instrument_id,
            submitted_ts=30,
            rfq_id="RFQ-1",
        ),
    )
    eng._schedule(
        40,
        EventPriority.INBOUND_ACTION,
        "INBOUND_ACTION",
        SubmitQuote(
            action_id="q2",
            agent_id="a1",
            instrument_id=cfg.instrument_id,
            submitted_ts=20,
            rfq_id="RFQ-2",
            price_ticks=101,
        ),
    )
    eng.run_to_completion()
    rejects = [e for e in eng.events if e.event_type is EventType.QUOTE_REJECTED]
    assert len(rejects) == 1
    assert rejects[0].payload["rfq_id"] == "RFQ-2"
    assert rejects[0].payload["code"] == RejectionCode.RISK_REJECTED.value


def test_11_overlapping_opposing_commitments_no_cross_side_netting() -> None:
    rm = RiskManager(position_limit=10)
    assert rm.reserve(Reservation("r-buy", "a1", "BUY", 8, "RFQ_QUOTE"), current_inventory=0)
    assert rm.reserve(Reservation("r-sell", "a1", "SELL", 8, "RFQ_QUOTE"), current_inventory=0)
    assert rm.pending_totals("a1") == (8, 8)
    # Adding 3 more BUY must fail (0 + 8 + 3 = 11 > 10), even though SELL pending is 8.
    assert not rm.can_reserve("a1", current_inventory=0, dealer_side="BUY", qty=3)
    # Adding 2 more BUY fits exact limit (0 + 8 + 2 = 10 <= 10).
    assert rm.can_reserve("a1", current_inventory=0, dealer_side="BUY", qty=2)


def test_12_exchange_ioc_partial_fill_expired_residual_fee_on_executed_only() -> None:
    cfg = _base_config(exchange_depth_per_side=4, exchange_fee_per_lot=3)
    eng = QuoteSimulationEngine(
        cfg,
        [_ScriptedAgent("a1")],
        exogenous_price_overrides={0: 100, 1000: 100},
        exogenous_rfqs=[],
    )
    eng.initialize()
    eng._schedule(
        20,
        EventPriority.INBOUND_ACTION,
        "INBOUND_ACTION",
        SubmitIOC(
            action_id="ioc-1",
            agent_id="a1",
            instrument_id=cfg.instrument_id,
            submitted_ts=10,
            side=Side.BUY,
            qty=7,
            limit_price_ticks=102,
        ),
    )
    eng.run_to_completion()
    fills = [e for e in eng.events if e.event_type is EventType.FILL]
    expired = [e for e in eng.events if e.event_type is EventType.ORDER_EXPIRED]
    assert len(fills) == 1
    assert fills[0].payload["qty"] == 4
    assert fills[0].payload["price_ticks"] == 102
    assert fills[0].payload["fee"] == 12  # 4 * 3 (executed qty only!)
    assert len(expired) == 1
    assert expired[0].payload["expired_qty"] == 3
    assert expired[0].payload["filled_qty"] == 4


def test_13_stale_observation_nonmarketable_ioc_at_venue_arrival() -> None:
    cfg = _base_config(exchange_half_spread_ticks=2)
    eng = QuoteSimulationEngine(
        cfg,
        [_ScriptedAgent("a1")],
        exogenous_price_overrides={0: 100, 15: 110, 1000: 110},
        exogenous_rfqs=[],
    )
    eng.initialize()
    # Agent saw ask=102 at t=0, submits BUY IOC limit=102 arriving at t=20 after mid moved to 110!
    eng._schedule(
        20,
        EventPriority.INBOUND_ACTION,
        "INBOUND_ACTION",
        SubmitIOC(
            action_id="ioc-stale",
            agent_id="a1",
            instrument_id=cfg.instrument_id,
            submitted_ts=10,
            side=Side.BUY,
            qty=2,
            limit_price_ticks=102,
        ),
    )
    eng.run_to_completion()
    rejects = [e for e in eng.events if e.event_type is EventType.ORDER_REJECTED]
    assert len(rejects) == 1
    assert rejects[0].payload["code"] == RejectionCode.NONMARKETABLE.value
    assert [e for e in eng.events if e.event_type is EventType.FILL] == []


def test_14_position_limit_boundary_exact_admit_and_reject() -> None:
    rm = RiskManager(position_limit=10)
    # inv = 4, pending BUY = 6 => I + B_pending == L (exact admit)
    assert rm.reserve(Reservation("r1", "a1", "BUY", 6, "RFQ_QUOTE"), current_inventory=4)
    # inv = 4, pending BUY = 6 + 1 => L + 1 (reject)
    assert not rm.reserve(Reservation("r2", "a1", "BUY", 1, "RFQ_QUOTE"), current_inventory=4)
    assert rm.pending_totals("a1") == (6, 0)


def test_15_terminal_settlement_long_residual() -> None:
    ledger = AccountingLedger(["a1"], initial_cash=10_000, tick_value=10, instrument_id="SIM_EQ_01")
    ledger.apply_fill(
        fill_id="F1",
        event_ts=1,
        venue="EXCHANGE",
        agent_id="a1",
        counterparty="EXCHANGE",
        signed_qty=3,
        price_ticks=100,
        fee=0,
    )
    entry = ledger.settle_agent(
        fill_id="S1",
        event_ts=100,
        agent_id="a1",
        frozen_mid_ticks=100,
        terminal_half_spread_ticks=2,
        terminal_fee_per_lot=5,
    )
    assert entry is not None
    assert entry.price_ticks == 98  # M* - h_terminal
    assert entry.fee == 15  # 3 * f_terminal
    assert ledger.accounts["a1"].inventory == 0
    assert ledger.accounts["a1"].terminal_cost == 3 * (2 * 10 + 5)  # 75
    assert ledger.net_pnl("a1", 100) == -75
    ledger.verify_invariants()


def test_16_terminal_settlement_short_residual() -> None:
    ledger = AccountingLedger(["a1"], initial_cash=10_000, tick_value=10, instrument_id="SIM_EQ_01")
    ledger.apply_fill(
        fill_id="F1",
        event_ts=1,
        venue="EXCHANGE",
        agent_id="a1",
        counterparty="EXCHANGE",
        signed_qty=-4,
        price_ticks=100,
        fee=0,
    )
    entry = ledger.settle_agent(
        fill_id="S1",
        event_ts=100,
        agent_id="a1",
        frozen_mid_ticks=100,
        terminal_half_spread_ticks=2,
        terminal_fee_per_lot=5,
    )
    assert entry is not None
    assert entry.price_ticks == 102  # M* + h_terminal
    assert entry.fee == 20  # 4 * f_terminal
    assert ledger.accounts["a1"].inventory == 0
    assert ledger.accounts["a1"].terminal_cost == 4 * (2 * 10 + 5)  # 100
    assert ledger.net_pnl("a1", 100) == -100
    ledger.verify_invariants()


def test_17_terminal_settlement_flat_residual_zero_cost() -> None:
    ledger = AccountingLedger(["a1"], initial_cash=10_000, tick_value=10, instrument_id="SIM_EQ_01")
    entry = ledger.settle_agent(
        fill_id="S1",
        event_ts=100,
        agent_id="a1",
        frozen_mid_ticks=100,
        terminal_half_spread_ticks=2,
        terminal_fee_per_lot=5,
    )
    assert entry is None
    assert ledger.accounts["a1"].terminal_cost == 0
    assert ledger.accounts["a1"].inventory == 0
    assert ledger.net_pnl("a1", 100) == 0
    ledger.verify_invariants()


def test_18_duplicate_fill_id_rejected() -> None:
    ledger = AccountingLedger(["a1"], initial_cash=10_000, tick_value=10, instrument_id="SIM_EQ_01")
    ledger.apply_fill(
        fill_id="DUP-1",
        event_ts=1,
        venue="RFQ",
        agent_id="a1",
        counterparty="RFQ_CLIENT",
        signed_qty=1,
        price_ticks=100,
        fee=0,
    )
    with pytest.raises(ValueError, match="Duplicate fill_id"):
        ledger.apply_fill(
            fill_id="DUP-1",
            event_ts=2,
            venue="RFQ",
            agent_id="a1",
            counterparty="RFQ_CLIENT",
            signed_qty=-1,
            price_ticks=101,
            fee=0,
        )
    assert ledger.accounts["a1"].inventory == 1
    ledger.verify_invariants()

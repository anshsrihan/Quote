"""Regression tests for findings from Codex Phase 1 review (REQ-0002)."""

from __future__ import annotations

import random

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
from quote_platform.core.types import EventType, Side
from quote_platform.evaluation.runner import adapt_agents, default_round1_agents
from quote_platform.simulation.engine import AgentObservationBatch, QuoteSimulationEngine
from quote_platform.simulation.replay import replay_from_events


def test_seed_10005_full_leaderboard_replay_parity() -> None:
    """Codex P0 regression: seed 10005 diverged on max_drawdown (1300 live vs 1020 replay)."""
    cfg = Round1Config(master_seed=10005)
    engine = QuoteSimulationEngine(cfg, adapt_agents(default_round1_agents(), cfg))
    result = engine.run_to_completion()
    replay = replay_from_events(result.events, cfg, engine.agent_ids)
    assert replay["leaderboard"] == result.leaderboard


def test_negative_liquidation_price_rejected() -> None:
    """Codex P0 regression: mid=1, h_terminal=2 must raise, never silently settle negative."""
    with pytest.raises(ValueError, match="min_mid_ticks"):
        Round1Config(min_mid_ticks=1, terminal_half_spread_ticks=2)

    ledger = AccountingLedger(["a1"], initial_cash=1000, tick_value=10, instrument_id="EQ")
    ledger.apply_fill(
        fill_id="F1",
        event_ts=1,
        venue="RFQ",
        agent_id="a1",
        counterparty="RFQ_CLIENT",
        signed_qty=1,
        price_ticks=1,
        fee=0,
        mark_ticks=1,
    )
    with pytest.raises(ValueError, match="Negative terminal liquidation price"):
        ledger.settle_agent(
            fill_id="S1",
            event_ts=2,
            agent_id="a1",
            frozen_mid_ticks=1,
            terminal_half_spread_ticks=2,
            terminal_fee_per_lot=0,
        )


class _RichRandomAgent:
    """Submits quotes, replacements, cancellations, and simultaneous IOC orders."""

    def __init__(self, agent_id: str, seed: int) -> None:
        self.agent_id = agent_id
        self._rng = random.Random(seed)
        self._seq = 0
        self._live_rfqs: list[tuple[str, Side, int]] = []

    def _next_id(self) -> str:
        self._seq += 1
        return f"{self.agent_id}-{self._seq}"

    def on_observations(self, batch: AgentObservationBatch) -> list[AgentAction]:
        actions: list[AgentAction] = []
        for ev in batch.events:
            if ev.event_type is EventType.RFQ_OPENED:
                rfq_id = str(ev.payload["rfq_id"])
                side = Side(ev.payload["client_side"])
                self._live_rfqs.append((rfq_id, side, batch.last_mid_ticks))
                px = (
                    max(1, batch.last_mid_ticks + self._rng.randint(-1, 3))
                    if side is Side.BUY
                    else max(1, batch.last_mid_ticks - self._rng.randint(-1, 3))
                )
                actions.append(
                    SubmitQuote(
                        action_id=self._next_id(),
                        agent_id=self.agent_id,
                        instrument_id=batch.instrument_id,
                        submitted_ts=batch.sim_time_us,
                        rfq_id=rfq_id,
                        price_ticks=px,
                    )
                )
            elif ev.event_type is EventType.RFQ_CLOSED:
                rid = str(ev.payload["rfq_id"])
                self._live_rfqs = [item for item in self._live_rfqs if item[0] != rid]

        # Randomly replace or cancel an existing active RFQ quote.
        if self._live_rfqs and len(actions) < 20:
            rfq_id, side, ref_mid = self._rng.choice(self._live_rfqs)
            roll = self._rng.random()
            if roll < 0.35:
                px = (
                    max(1, ref_mid + self._rng.randint(-1, 2))
                    if side is Side.BUY
                    else max(1, ref_mid - self._rng.randint(-1, 2))
                )
                actions.append(
                    ReplaceQuote(
                        action_id=self._next_id(),
                        agent_id=self.agent_id,
                        instrument_id=batch.instrument_id,
                        submitted_ts=batch.sim_time_us,
                        rfq_id=rfq_id,
                        price_ticks=px,
                    )
                )
            elif roll < 0.55:
                actions.append(
                    CancelQuote(
                        action_id=self._next_id(),
                        agent_id=self.agent_id,
                        instrument_id=batch.instrument_id,
                        submitted_ts=batch.sim_time_us,
                        rfq_id=rfq_id,
                    )
                )

        # Frequent marketable IOCs create simultaneous finite-depth contention.
        if self._rng.random() < 0.65 and len(actions) < 24:
            ioc_side = Side.BUY if self._rng.random() < 0.5 else Side.SELL
            limit_px = batch.last_ask_ticks if ioc_side is Side.BUY else batch.last_bid_ticks
            actions.append(
                SubmitIOC(
                    action_id=self._next_id(),
                    agent_id=self.agent_id,
                    instrument_id=batch.instrument_id,
                    submitted_ts=batch.sim_time_us,
                    side=ioc_side,
                    qty=self._rng.randint(1, 15),
                    limit_price_ticks=limit_px,
                )
            )
        return actions

    def on_session_end(self, summary: dict) -> None:
        return None


def test_100_sessions_10000_qualifying_economic_transitions() -> None:
    """Codex P0: >=10,000 qualifying quote/order/cancel/fill transitions across 100 sessions."""
    qualifying = {
        EventType.QUOTE_ACCEPTED,
        EventType.QUOTE_REJECTED,
        EventType.QUOTE_CANCELLED,
        EventType.QUOTE_EXPIRED,
        EventType.ORDER_ACCEPTED,
        EventType.ORDER_REJECTED,
        EventType.ORDER_EXPIRED,
        EventType.FILL,
    }
    counts: dict[str, int] = {et.value: 0 for et in qualifying}
    total_qualifying = 0

    for seed in range(3000, 3100):
        cfg = Round1Config(
            session_duration_us=4_000_000,
            update_interval_us=200_000,
            rfq_interval_us=200_000,
            rfq_arrival_prob=0.95,
            rfq_ttl_us=300_000,
            exchange_depth_per_side=12,
            position_limit=50,
            master_seed=seed,
        )
        agents = [
            _RichRandomAgent("r1", seed * 10 + 1),
            _RichRandomAgent("r2", seed * 10 + 2),
            _RichRandomAgent("r3", seed * 10 + 3),
        ]
        engine = QuoteSimulationEngine(cfg, agents)
        res = engine.run_to_completion()

        # Verify full ledger-only replay parity on EVERY session.
        replay = replay_from_events(res.events, cfg, engine.agent_ids)
        assert replay["leaderboard"] == res.leaderboard

        # Verify zero residual inventory and zero post-settlement reservations.
        for row in res.leaderboard:
            assert row["inventory"] == 0
        for aid in engine.agent_ids:
            assert engine.risk.pending_totals(aid) == (0, 0)

        for ev in res.events:
            if ev.event_type in qualifying:
                counts[ev.event_type.value] += 1
                total_qualifying += 1

    assert total_qualifying >= 10_000, f"Only {total_qualifying} qualifying transitions: {counts}"
    assert counts[EventType.QUOTE_CANCELLED.value] > 0, f"No cancellations: {counts}"
    assert counts[EventType.ORDER_EXPIRED.value] > 0, f"No partial/expired IOCs: {counts}"
    assert counts[EventType.FILL.value] > 0, f"No fills: {counts}"


class _SimultaneousIOCAgent:
    """Submits a single marketable BUY IOC on the very first observation batch."""

    def __init__(self, agent_id: str, qty: int) -> None:
        self.agent_id = agent_id
        self._qty = qty
        self._sent = False

    def on_observations(self, batch: AgentObservationBatch) -> list[AgentAction]:
        if self._sent:
            return []
        self._sent = True
        return [
            SubmitIOC(
                action_id=f"{self.agent_id}-ioc-1",
                agent_id=self.agent_id,
                instrument_id=batch.instrument_id,
                submitted_ts=batch.sim_time_us,
                side=Side.BUY,
                qty=self._qty,
                limit_price_ticks=batch.last_ask_ticks,
            )
        ]

    def on_session_end(self, summary: dict) -> None:
        return None


def test_simultaneous_finite_depth_contention_and_order_invariance() -> None:
    """Codex P0: 3 individually executable orders (qty=6 each <= depth=10, combined=18 > 10)."""
    cfg = Round1Config(
        session_duration_us=200_000,
        update_interval_us=500_000,
        rfq_arrival_prob=0.0,
        exchange_depth_per_side=10,
        position_limit=50,
        action_latency_us=10,
        feed_latency_us=5,
        master_seed=12345,
    )
    fwd_agents = [
        _SimultaneousIOCAgent("a1", 6),
        _SimultaneousIOCAgent("a2", 6),
        _SimultaneousIOCAgent("a3", 6),
    ]
    rev_agents = [
        _SimultaneousIOCAgent("a3", 6),
        _SimultaneousIOCAgent("a2", 6),
        _SimultaneousIOCAgent("a1", 6),
    ]
    res_fwd = QuoteSimulationEngine(cfg, fwd_agents).run_to_completion()
    res_rev = QuoteSimulationEngine(cfg, rev_agents).run_to_completion()

    ex_fills = [
        e
        for e in res_fwd.events
        if e.event_type is EventType.FILL and e.payload["venue"] == "EXCHANGE"
    ]
    ex_expired = [
        e for e in res_fwd.events if e.event_type is EventType.ORDER_EXPIRED
    ]
    ex_rejected = [
        e for e in res_fwd.events if e.event_type is EventType.ORDER_REJECTED
    ]
    total_filled = sum(abs(int(e.payload["signed_qty"])) for e in ex_fills)
    total_expired = sum(int(e.payload["expired_qty"]) for e in ex_expired)

    # 3 orders x 6 lots = 18 requested against depth 10:
    # 1 full fill (6), 1 partial fill (4) + expired residual (2), 1 rejected at 0 depth (6).
    assert total_filled == 10
    assert total_expired == 2
    assert len(ex_rejected) == 1
    assert ex_rejected[0].payload["code"] == "NONMARKETABLE"
    assert res_fwd.event_hash == res_rev.event_hash
    assert res_fwd.leaderboard == res_rev.leaderboard

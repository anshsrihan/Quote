from __future__ import annotations

from typing import Any

import pytest

from agents.baseline.fixed_spread import AbstainingAgent
from agents.primary.inventory_aware import Round1PrimaryAgent
from quote_platform.core.actions import AgentAction, SubmitIOC, SubmitQuote
from quote_platform.core.config import Round1Config
from quote_platform.core.types import EventType, SessionState, Side
from quote_platform.simulation.engine import AgentObservationBatch, QuoteSimulationEngine
from quote_platform.simulation.replay import replay_from_events


class _DeterministicDealer:
    def __init__(self, agent_id: str, half_spread: int = 1) -> None:
        self.agent_id = agent_id
        self.half_spread = half_spread
        self._seq = 0

    def on_observations(self, batch: AgentObservationBatch) -> list[AgentAction]:
        actions: list[AgentAction] = []
        for ev in batch.events:
            if ev.event_type is EventType.RFQ_OPENED:
                self._seq += 1
                side = Side(ev.payload["client_side"])
                px = (
                    batch.last_mid_ticks + self.half_spread
                    if side is Side.BUY
                    else max(1, batch.last_mid_ticks - self.half_spread)
                )
                actions.append(
                    SubmitQuote(
                        action_id=f"{self.agent_id}-{self._seq}",
                        agent_id=self.agent_id,
                        instrument_id=batch.instrument_id,
                        submitted_ts=batch.sim_time_us,
                        rfq_id=ev.payload["rfq_id"],
                        price_ticks=px,
                    )
                )
        if abs(batch.inventory) > 8:
            self._seq += 1
            if batch.inventory > 0:
                actions.append(
                    SubmitIOC(
                        action_id=f"{self.agent_id}-{self._seq}",
                        agent_id=self.agent_id,
                        instrument_id=batch.instrument_id,
                        submitted_ts=batch.sim_time_us,
                        side=Side.SELL,
                        qty=min(batch.inventory - 2, batch.last_bid_depth),
                        limit_price_ticks=batch.last_bid_ticks,
                    )
                )
            else:
                actions.append(
                    SubmitIOC(
                        action_id=f"{self.agent_id}-{self._seq}",
                        agent_id=self.agent_id,
                        instrument_id=batch.instrument_id,
                        submitted_ts=batch.sim_time_us,
                        side=Side.BUY,
                        qty=min(-batch.inventory - 2, batch.last_ask_depth),
                        limit_price_ticks=batch.last_ask_ticks,
                    )
                )
        return actions

    def on_session_end(self, summary: dict[str, Any]) -> None:
        del summary


def test_three_repeated_runs_identical() -> None:
    cfg = Round1Config(session_duration_us=5_000_000, master_seed=2026)
    results = []
    for _ in range(3):
        eng = QuoteSimulationEngine(
            cfg,
            [_DeterministicDealer("d1", 1), _DeterministicDealer("d2", 2)],
            run_id="repeat-run",
        )
        results.append(eng.run_to_completion())

    hashes = [r.event_hash for r in results]
    assert hashes[0] == hashes[1] == hashes[2]
    assert results[0].leaderboard == results[1].leaderboard == results[2].leaderboard
    fills0 = [e.canonical_dict() for e in results[0].events if e.event_type is EventType.FILL]
    fills1 = [e.canonical_dict() for e in results[1].events if e.event_type is EventType.FILL]
    fills2 = [e.canonical_dict() for e in results[2].events if e.event_type is EventType.FILL]
    assert fills0 == fills1 == fills2


def test_pure_ledger_replay_matches_engine() -> None:
    cfg = Round1Config(session_duration_us=5_000_000, master_seed=314)
    eng = QuoteSimulationEngine(
        cfg,
        [_DeterministicDealer("d1", 1), _DeterministicDealer("d2", 2)],
        run_id="replay-run",
    )
    res = eng.run_to_completion()
    replayed = replay_from_events(res.events, cfg, eng.agent_ids)

    assert replayed["frozen_mid_ticks"] == res.final_mid_ticks
    assert replayed["leaderboard"] == res.leaderboard
    for row in res.leaderboard:
        aid = str(row["agent_id"])
        assert replayed["accounts"][aid]["cash"] == row["cash"]
        assert replayed["accounts"][aid]["inventory"] == row["inventory"]
        assert replayed["accounts"][aid]["net_pnl"] == row["net_pnl"]


def test_invalid_session_state_transition_rejected() -> None:
    cfg = Round1Config(session_duration_us=1_000_000, master_seed=1)
    eng = QuoteSimulationEngine(cfg, [_DeterministicDealer("d1")])
    with pytest.raises(ValueError, match="Invalid session state transition"):
        eng._transition(SessionState.FINALIZED)
    eng.initialize()
    with pytest.raises(ValueError, match="Invalid session state transition"):
        eng._transition(SessionState.INITIALIZED)


def test_abstaining_agent_zero_fills_fees_pnl() -> None:
    cfg = Round1Config(session_duration_us=2_000_000, master_seed=42)
    eng = QuoteSimulationEngine(cfg, [AbstainingAgent(agent_id="abstainer")])
    res = eng.run_to_completion()
    row = res.leaderboard[0]
    assert row["agent_id"] == "abstainer"
    assert row["rfq_wins"] == 0
    assert row["exchange_fills"] == 0
    assert row["fees_paid"] == 0
    assert row["net_pnl"] == 0


def test_primary_agent_post_fill_hedging_respects_feed_latency() -> None:
    cfg = Round1Config(
        session_duration_us=2_000_000,
        update_interval_us=500_000,
        rfq_ttl_us=100_000,
        feed_latency_us=50_000,
        action_latency_us=10_000,
        position_limit=50,
        master_seed=9,
    )
    rfqs = [
        {
            "rfq_id": "RFQ-HEDGE",
            "client_side": "SELL",
            "qty": 10,
            "issued_ts": 0,
            "ttl_us": 100_000,
            "reservation_price_ticks": 9_995,
        }
    ]
    agent = Round1PrimaryAgent(
        agent_id="primary",
        base_half_spread_ticks=2,
        hedge_threshold_lots=5,
        hedge_target_lots=1,
    )
    eng = QuoteSimulationEngine(
        cfg,
        [agent],
        exogenous_price_overrides={0: 10_000, 500_000: 10_000},
        exogenous_rfqs=rfqs,
    )
    res = eng.run_to_completion()
    rfq_fills = [
        e for e in res.events if e.event_type is EventType.FILL and e.payload["venue"] == "RFQ"
    ]
    assert len(rfq_fills) == 1
    fill_available_ts = rfq_fills[0].available_ts

    hedge_orders = [
        e
        for e in res.events
        if e.event_type in (EventType.ORDER_ACCEPTED, EventType.ORDER_REJECTED)
    ]
    assert len(hedge_orders) >= 1
    # Any hedge order must arrive strictly after fill_available_ts + action_latency_us.
    assert hedge_orders[0].event_ts >= fill_available_ts + cfg.action_latency_us

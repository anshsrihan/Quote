from __future__ import annotations

import itertools
from typing import Any

from quote_platform.core.actions import AgentAction, SubmitQuote
from quote_platform.core.config import Round1Config
from quote_platform.core.rng import tie_break_winner
from quote_platform.core.types import EventType, RecipientScope, Side
from quote_platform.simulation.engine import AgentObservationBatch, QuoteSimulationEngine


class _RecordingQuoter:
    def __init__(self, agent_id: str, half_spread: int = 1) -> None:
        self.agent_id = agent_id
        self.half_spread = half_spread
        self._seq = 0
        self.decisions: list[tuple[int, list[dict[str, Any]]]] = []
        self.batches: list[AgentObservationBatch] = []

    def on_observations(self, batch: AgentObservationBatch) -> list[AgentAction]:
        self.batches.append(batch)
        actions: list[AgentAction] = []
        for ev in batch.events:
            if ev.event_type is not EventType.RFQ_OPENED:
                continue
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
        self.decisions.append((batch.sim_time_us, [a.model_dump(mode="json") for a in actions]))
        return actions

    def on_session_end(self, summary: dict[str, Any]) -> None:
        del summary


def test_prefix_causality() -> None:
    t_cut = 1_000_000
    cfg = Round1Config(
        session_duration_us=3_000_000,
        update_interval_us=100_000,
        rfq_ttl_us=200_000,
        action_latency_us=1_000,
        feed_latency_us=1_000,
        master_seed=11,
    )
    common_rfqs = [
        {
            "rfq_id": "RFQ-PRE-1",
            "client_side": "BUY",
            "qty": 2,
            "issued_ts": 100_000,
            "ttl_us": 200_000,
            "reservation_price_ticks": 10_005,
        },
        {
            "rfq_id": "RFQ-PRE-2",
            "client_side": "SELL",
            "qty": 3,
            "issued_ts": 500_000,
            "ttl_us": 200_000,
            "reservation_price_ticks": 9_995,
        },
    ]
    prices_a = {0: 10_000, 500_000: 10_001, 1_500_000: 10_002, 2_000_000: 10_003}
    prices_b = {0: 10_000, 500_000: 10_001, 1_500_000: 15_000, 2_000_000: 5_000}
    rfqs_a = list(common_rfqs) + [
        {
            "rfq_id": "RFQ-POST-A",
            "client_side": "BUY",
            "qty": 1,
            "issued_ts": 1_200_000,
            "ttl_us": 200_000,
            "reservation_price_ticks": 10_010,
        }
    ]
    rfqs_b = list(common_rfqs) + [
        {
            "rfq_id": "RFQ-POST-B1",
            "client_side": "SELL",
            "qty": 9,
            "issued_ts": 1_100_000,
            "ttl_us": 200_000,
            "reservation_price_ticks": 5_000,
        },
        {
            "rfq_id": "RFQ-POST-B2",
            "client_side": "BUY",
            "qty": 8,
            "issued_ts": 1_600_000,
            "ttl_us": 200_000,
            "reservation_price_ticks": 20_000,
        },
    ]

    agent_a = _RecordingQuoter("a1")
    agent_b = _RecordingQuoter("a1")
    eng_a = QuoteSimulationEngine(
        cfg,
        [agent_a],
        run_id="prefix-run",
        exogenous_price_overrides=prices_a,
        exogenous_rfqs=rfqs_a,
    )
    eng_b = QuoteSimulationEngine(
        cfg,
        [agent_b],
        run_id="prefix-run",
        exogenous_price_overrides=prices_b,
        exogenous_rfqs=rfqs_b,
    )
    res_a = eng_a.run_to_completion()
    res_b = eng_b.run_to_completion()

    prefix_events_a = [e.canonical_dict() for e in res_a.events if e.event_ts <= t_cut]
    prefix_events_b = [e.canonical_dict() for e in res_b.events if e.event_ts <= t_cut]
    assert prefix_events_a == prefix_events_b

    prefix_dec_a = [d for d in agent_a.decisions if d[0] <= t_cut]
    prefix_dec_b = [d for d in agent_b.decisions if d[0] <= t_cut]
    assert prefix_dec_a == prefix_dec_b


def test_strategy_independence_of_exogenous_streams() -> None:
    cfg = Round1Config(session_duration_us=3_000_000, master_seed=123)
    res1 = QuoteSimulationEngine(
        cfg,
        [_RecordingQuoter("a1", half_spread=1)],
        run_id="ind-run",
    ).run_to_completion()
    res2 = QuoteSimulationEngine(
        cfg,
        [_RecordingQuoter("a1", half_spread=5), _RecordingQuoter("a2", half_spread=2)],
        run_id="ind-run",
    ).run_to_completion()

    mkt1 = [
        (e.event_ts, e.payload["mid_ticks"])
        for e in res1.events
        if e.event_type is EventType.MARKET_UPDATE
        and e.payload.get("reason") == "SCHEDULED_UPDATE"
    ]
    mkt2 = [
        (e.event_ts, e.payload["mid_ticks"])
        for e in res2.events
        if e.event_type is EventType.MARKET_UPDATE
        and e.payload.get("reason") == "SCHEDULED_UPDATE"
    ]
    assert mkt1 == mkt2

    rfq1 = [e.payload for e in res1.events if e.event_type is EventType.RFQ_OPENED]
    rfq2 = [e.payload for e in res2.events if e.event_type is EventType.RFQ_OPENED]
    assert rfq1 == rfq2


def test_registration_order_invariance() -> None:
    cfg = Round1Config(session_duration_us=3_000_000, master_seed=777)
    res_ab = QuoteSimulationEngine(
        cfg,
        [_RecordingQuoter("alpha", 1), _RecordingQuoter("beta", 1)],
        run_id="reg-order",
    ).run_to_completion()
    res_ba = QuoteSimulationEngine(
        cfg,
        [_RecordingQuoter("beta", 1), _RecordingQuoter("alpha", 1)],
        run_id="reg-order",
    ).run_to_completion()

    assert res_ab.event_hash == res_ba.event_hash
    assert res_ab.leaderboard == res_ba.leaderboard


def test_hidden_reservation_and_competitor_quotes_non_leakage() -> None:
    cfg = Round1Config(session_duration_us=2_000_000, master_seed=55)
    a1 = _RecordingQuoter("a1", half_spread=1)
    a2 = _RecordingQuoter("a2", half_spread=3)
    res = QuoteSimulationEngine(cfg, [a1, a2], run_id="leak-test").run_to_completion()

    forbidden_keys = {
        "reservation_price",
        "reservation_price_ticks",
        "reservation_spread_ticks",
        "active_quotes",
        "all_quotes",
        "losing_quotes",
        "competitor_quotes",
    }
    for ev in res.events:
        if ev.event_type in (EventType.RFQ_OPENED, EventType.RFQ_CLOSED):
            assert ev.recipient_scope is RecipientScope.PUBLIC
            assert forbidden_keys.isdisjoint(ev.payload.keys())
        if ev.event_type is EventType.RFQ_OUTCOME and ev.payload.get("outcome") == "LOST":
            assert forbidden_keys.isdisjoint(ev.payload.keys())

    for agent in (a1, a2):
        for batch in agent.batches:
            for rfq in batch.open_rfqs:
                assert forbidden_keys.isdisjoint(rfq.keys())
            for ev in batch.events:
                assert forbidden_keys.isdisjoint(ev.payload.keys())


def test_tie_break_uniformity_10000_trials() -> None:
    wins = {"a": 0, "b": 0}
    n = 10_000
    for i in range(n):
        winner = tie_break_winner(2026, f"RFQ-{i}", ["a", "b"])
        wins[winner] += 1
    assert 0.48 <= wins["a"] / n <= 0.52
    assert 0.48 <= wins["b"] / n <= 0.52


def test_multiway_tie_break_permutation_determinism() -> None:
    participants = ["alpha", "beta", "gamma", "delta"]
    results = {
        tie_break_winner(42, "RFQ-PERM", list(perm))
        for perm in itertools.permutations(participants)
    }
    assert len(results) == 1

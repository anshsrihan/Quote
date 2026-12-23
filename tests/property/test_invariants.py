from __future__ import annotations

import random

from hypothesis import given, settings
from hypothesis import strategies as st

from quote_platform.accounting.ledger import AccountingLedger
from quote_platform.core.actions import AgentAction, SubmitIOC, SubmitQuote
from quote_platform.core.config import Round1Config
from quote_platform.core.types import EventType, Side
from quote_platform.simulation.engine import AgentObservationBatch, QuoteSimulationEngine


@settings(max_examples=200, deadline=None)
@given(
    ops=st.lists(
        st.tuples(
            st.sampled_from(["a1", "a2", "a3"]),
            st.sampled_from(["RFQ", "EXCHANGE"]),
            st.integers(min_value=-20, max_value=20).filter(lambda q: q != 0),
            st.integers(min_value=1, max_value=500),
            st.integers(min_value=0, max_value=25),
        ),
        min_size=1,
        max_size=40,
    ),
    settle=st.booleans(),
    mid_mark=st.integers(min_value=2, max_value=500),
)
def test_hypothesis_ledger_invariants(
    ops: list[tuple[str, str, int, int, int]],
    settle: bool,
    mid_mark: int,
) -> None:
    agents = ("a1", "a2", "a3")
    ledger = AccountingLedger(agents, initial_cash=1_000_000, tick_value=10, instrument_id="EQ")
    expected_inv = {aid: 0 for aid in agents}

    for idx, (aid, venue, signed_qty, price_ticks, fee) in enumerate(ops, start=1):
        ledger.apply_fill(
            fill_id=f"F-{idx}",
            event_ts=idx,
            venue=venue,
            agent_id=aid,
            counterparty="RFQ_CLIENT" if venue == "RFQ" else "EXCHANGE",
            signed_qty=signed_qty,
            price_ticks=price_ticks,
            fee=fee,
            mark_ticks=mid_mark,
        )
        expected_inv[aid] += signed_qty
        ledger.verify_invariants()
        assert ledger.accounts[aid].inventory == expected_inv[aid]

    if settle:
        for aid in agents:
            ledger.settle_agent(
                fill_id=f"S-{aid}",
                event_ts=len(ops) + 1,
                agent_id=aid,
                frozen_mid_ticks=mid_mark,
                terminal_half_spread_ticks=2,
                terminal_fee_per_lot=1,
            )
            assert ledger.accounts[aid].inventory == 0
        ledger.verify_invariants()


class _RandomAgent:
    def __init__(self, agent_id: str, seed: int) -> None:
        self.agent_id = agent_id
        self._rng = random.Random(seed)
        self._seq = 0

    def on_observations(self, batch: AgentObservationBatch) -> list[AgentAction]:
        actions: list[AgentAction] = []
        for ev in batch.events:
            if ev.event_type is EventType.RFQ_OPENED and self._rng.random() < 0.85:
                self._seq += 1
                side = Side(ev.payload["client_side"])
                offset = self._rng.randint(-1, 3)
                px = (
                    max(1, batch.last_mid_ticks + offset)
                    if side is Side.BUY
                    else max(1, batch.last_mid_ticks - offset)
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
        if abs(batch.inventory) > 5 and self._rng.random() < 0.5:
            self._seq += 1
            if batch.inventory > 0:
                actions.append(
                    SubmitIOC(
                        action_id=f"{self.agent_id}-{self._seq}",
                        agent_id=self.agent_id,
                        instrument_id=batch.instrument_id,
                        submitted_ts=batch.sim_time_us,
                        side=Side.SELL,
                        qty=min(batch.inventory, 5),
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
                        qty=min(-batch.inventory, 5),
                        limit_price_ticks=batch.last_ask_ticks,
                    )
                )
        return actions

    def on_session_end(self, summary: dict[str, object]) -> None:
        del summary


def test_100_deterministic_randomized_sessions_invariants() -> None:
    total_events = 0
    for seed in range(100):
        cfg = Round1Config(
            session_duration_us=3_000_000,
            update_interval_us=100_000,
            rfq_interval_us=150_000,
            rfq_arrival_prob=0.8,
            rfq_ttl_us=250_000,
            position_limit=20,
            master_seed=seed,
        )
        agents = [_RandomAgent("a1", seed * 10 + 1), _RandomAgent("a2", seed * 10 + 2)]
        eng = QuoteSimulationEngine(cfg, agents)
        res = eng.run_to_completion()
        total_events += res.event_count

        eng.ledger.verify_invariants()
        fill_ids = [
            e.payload["fill_id"] for e in res.events if e.event_type is EventType.FILL
        ]
        assert len(fill_ids) == len(set(fill_ids))

        # Verify running position limit and quantity conservation across all fills.
        inv = {aid: 0 for aid in eng.agent_ids}
        for e in res.events:
            if e.event_type is EventType.FILL:
                aid = e.payload["agent_id"]
                inv[aid] += e.payload["signed_qty"]
                assert abs(inv[aid]) <= cfg.position_limit
            elif e.event_type is EventType.SETTLEMENT:
                aid = e.payload["agent_id"]
                inv[aid] += e.payload["signed_qty"]
                assert inv[aid] == 0

    assert total_events >= 10_000

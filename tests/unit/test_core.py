from __future__ import annotations

import pytest
from pydantic import TypeAdapter, ValidationError

from quote_platform.core.actions import (
    AgentAction,
    CancelQuote,
    DeclineRFQ,
    ReplaceQuote,
    SubmitIOC,
    SubmitQuote,
)
from quote_platform.core.config import Round1Config
from quote_platform.core.events import (
    JS_MAX_SAFE_INT,
    Event,
    canonical_event_hash,
    encode_js_safe,
)
from quote_platform.core.rng import SeededDomains
from quote_platform.core.types import EventType, RecipientScope, Side, require_int

_ACTION_ADAPTER = TypeAdapter(AgentAction)


class TestRequireInt:
    @pytest.mark.parametrize("bad", [True, False, 1.0, 1.5, "1", None, [1]])
    def test_rejects_non_int_types(self, bad: object) -> None:
        with pytest.raises(TypeError):
            require_int(bad, "x")

    def test_accepts_plain_int_and_bounds(self) -> None:
        assert require_int(0, "x") == 0
        assert require_int(42, "x") == 42
        with pytest.raises(ValueError):
            require_int(0, "x", allow_zero=False)
        with pytest.raises(ValueError):
            require_int(-1, "x", allow_negative=False)
        assert require_int(-5, "x", allow_negative=True) == -5


class TestRound1Config:
    def test_default_config_hash_deterministic(self) -> None:
        c1 = Round1Config()
        c2 = Round1Config()
        assert c1.config_hash() == c2.config_hash()
        assert len(c1.config_hash()) == 64

    def test_different_config_changes_hash(self) -> None:
        c1 = Round1Config(master_seed=1)
        c2 = Round1Config(master_seed=2)
        assert c1.config_hash() != c2.config_hash()

    def test_rejects_invalid_types_and_extra_fields(self) -> None:
        with pytest.raises((ValidationError, TypeError)):
            Round1Config(initial_cash=True)  # type: ignore[arg-type]
        with pytest.raises((ValidationError, TypeError)):
            Round1Config(tick_value=10.0)  # type: ignore[arg-type]
        with pytest.raises((ValidationError, TypeError)):
            Round1Config(position_limit="50")  # type: ignore[arg-type]
        with pytest.raises(ValidationError):
            Round1Config(unknown_field=123)  # type: ignore[call-arg]

    def test_rejects_invalid_invariants(self) -> None:
        with pytest.raises(ValidationError):
            Round1Config(action_latency_us=0)
        with pytest.raises(ValidationError):
            Round1Config(rfq_max_qty=2, rfq_min_qty=5)
        with pytest.raises(ValidationError):
            Round1Config(rfq_arrival_prob=1.5)
        with pytest.raises(ValidationError):
            Round1Config(rfq_reservation_spreads_ticks=())


class TestEventsAndJsSafe:
    def _make_event(self, **overrides: object) -> Event:
        data: dict[str, object] = {
            "run_id": "run-1",
            "event_id": "EVT-1",
            "sequence": 1,
            "event_type": EventType.MARKET_UPDATE,
            "event_ts": 100,
            "available_ts": 105,
            "instrument_id": "SIM_EQ_01",
            "recipient_scope": RecipientScope.PUBLIC,
            "recipient_id": None,
            "payload": {"mid_ticks": 10000},
        }
        data.update(overrides)
        return Event(**data)  # type: ignore[arg-type]

    def test_rejects_available_ts_before_event_ts(self) -> None:
        with pytest.raises(ValidationError):
            self._make_event(event_ts=100, available_ts=99)

    def test_recipient_scope_validation(self) -> None:
        with pytest.raises(ValidationError):
            self._make_event(recipient_scope=RecipientScope.PRIVATE, recipient_id=None)
        with pytest.raises(ValidationError):
            self._make_event(recipient_scope=RecipientScope.PUBLIC, recipient_id="agent-a")

    def test_canonical_event_hash_deterministic(self) -> None:
        e1 = self._make_event(sequence=1, event_id="EVT-1")
        e2 = self._make_event(sequence=2, event_id="EVT-2", payload={"a": 1, "b": 2})
        e2_reordered = self._make_event(sequence=2, event_id="EVT-2", payload={"b": 2, "a": 1})
        assert canonical_event_hash([e1, e2]) == canonical_event_hash([e1, e2_reordered])
        assert canonical_event_hash([e1, e2]) != canonical_event_hash([e2, e1])

    def test_encode_js_safe_converts_large_ints_to_strings(self) -> None:
        big_pos = JS_MAX_SAFE_INT + 1
        big_neg = -(JS_MAX_SAFE_INT + 1)
        encoded = encode_js_safe(
            {
                "safe_pos": JS_MAX_SAFE_INT,
                "safe_neg": -JS_MAX_SAFE_INT,
                "big_pos": big_pos,
                "big_neg": big_neg,
                "flag": True,
                "nested": [big_pos, 7],
            }
        )
        assert encoded["safe_pos"] == JS_MAX_SAFE_INT
        assert isinstance(encoded["safe_pos"], int)
        assert encoded["safe_neg"] == -JS_MAX_SAFE_INT
        assert encoded["big_pos"] == str(big_pos)
        assert isinstance(encoded["big_pos"], str)
        assert encoded["big_neg"] == str(big_neg)
        assert isinstance(encoded["big_neg"], str)
        assert encoded["flag"] is True
        assert encoded["nested"] == [str(big_pos), 7]


class TestAgentActions:
    def test_discriminated_union_parses_valid_actions(self) -> None:
        sq = _ACTION_ADAPTER.validate_python(
            {
                "action_id": "a1",
                "agent_id": "ag",
                "action_type": "SUBMIT_QUOTE",
                "instrument_id": "SIM_EQ_01",
                "submitted_ts": 10,
                "rfq_id": "RFQ-1",
                "price_ticks": 100,
            }
        )
        assert isinstance(sq, SubmitQuote)

        rq = _ACTION_ADAPTER.validate_python(
            {
                "action_id": "a2",
                "agent_id": "ag",
                "action_type": "REPLACE_QUOTE",
                "instrument_id": "SIM_EQ_01",
                "submitted_ts": 11,
                "rfq_id": "RFQ-1",
                "price_ticks": 101,
            }
        )
        assert isinstance(rq, ReplaceQuote)

        cq = _ACTION_ADAPTER.validate_python(
            {
                "action_id": "a3",
                "agent_id": "ag",
                "action_type": "CANCEL_QUOTE",
                "instrument_id": "SIM_EQ_01",
                "submitted_ts": 12,
                "rfq_id": "RFQ-1",
            }
        )
        assert isinstance(cq, CancelQuote)

        dr = _ACTION_ADAPTER.validate_python(
            {
                "action_id": "a4",
                "agent_id": "ag",
                "action_type": "DECLINE_RFQ",
                "instrument_id": "SIM_EQ_01",
                "submitted_ts": 13,
                "rfq_id": "RFQ-1",
            }
        )
        assert isinstance(dr, DeclineRFQ)

        ioc = _ACTION_ADAPTER.validate_python(
            {
                "action_id": "a5",
                "agent_id": "ag",
                "action_type": "SUBMIT_IOC",
                "instrument_id": "SIM_EQ_01",
                "submitted_ts": 14,
                "side": Side.BUY.value,
                "qty": 3,
                "limit_price_ticks": 105,
            }
        )
        assert isinstance(ioc, SubmitIOC)

    @pytest.mark.parametrize(
        "bad_payload",
        [
            {
                "action_id": "a1",
                "agent_id": "ag",
                "action_type": "SUBMIT_QUOTE",
                "instrument_id": "SIM_EQ_01",
                "submitted_ts": 10.0,
                "rfq_id": "RFQ-1",
                "price_ticks": 100,
            },
            {
                "action_id": "a1",
                "agent_id": "ag",
                "action_type": "SUBMIT_QUOTE",
                "instrument_id": "SIM_EQ_01",
                "submitted_ts": True,
                "rfq_id": "RFQ-1",
                "price_ticks": 100,
            },
            {
                "action_id": "a1",
                "agent_id": "ag",
                "action_type": "SUBMIT_QUOTE",
                "instrument_id": "SIM_EQ_01",
                "submitted_ts": 10,
                "rfq_id": "RFQ-1",
                "price_ticks": 100.5,
            },
            {
                "action_id": "a1",
                "agent_id": "ag",
                "action_type": "SUBMIT_IOC",
                "instrument_id": "SIM_EQ_01",
                "submitted_ts": 10,
                "side": "BUY",
                "qty": True,
                "limit_price_ticks": 100,
            },
            {
                "action_id": "a1",
                "agent_id": "ag",
                "action_type": "SUBMIT_IOC",
                "instrument_id": "SIM_EQ_01",
                "submitted_ts": 10,
                "side": "BUY",
                "qty": 2,
                "limit_price_ticks": False,
            },
        ],
    )
    def test_rejects_floats_and_bools(self, bad_payload: dict[str, object]) -> None:
        with pytest.raises((ValidationError, TypeError)):
            _ACTION_ADAPTER.validate_python(bad_payload)


class TestSeededDomains:
    def test_domain_isolation(self) -> None:
        d1 = SeededDomains(12345)
        d2 = SeededDomains(12345)

        # Heavily advance prices and agent("alpha") on d1 only.
        for _ in range(50):
            d1.prices.random()
            d1.agent("alpha").randint(0, 1000)

        assert [d1.rfqs.random() for _ in range(5)] == [d2.rfqs.random() for _ in range(5)]
        assert [d1.auction_ties.random() for _ in range(5)] == [
            d2.auction_ties.random() for _ in range(5)
        ]
        assert [d1.exchange_allocation.random() for _ in range(5)] == [
            d2.exchange_allocation.random() for _ in range(5)
        ]
        assert [d1.agent("beta").random() for _ in range(5)] == [
            d2.agent("beta").random() for _ in range(5)
        ]

    def test_distinct_seeds_diverge(self) -> None:
        d1 = SeededDomains(1)
        d2 = SeededDomains(2)
        assert [d1.prices.randint(0, 10**6) for _ in range(10)] != [
            d2.prices.randint(0, 10**6) for _ in range(10)
        ]

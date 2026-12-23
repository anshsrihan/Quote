from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from .types import require_int

_INT_FIELDS = (
    "initial_mid_ticks",
    "min_mid_ticks",
    "update_interval_us",
    "exchange_half_spread_ticks",
    "exchange_depth_per_side",
    "session_duration_us",
    "rfq_interval_us",
    "rfq_ttl_us",
    "rfq_min_qty",
    "rfq_max_qty",
    "tick_value",
    "initial_cash",
    "position_limit",
    "max_order_qty",
    "min_price_ticks",
    "max_price_ticks",
    "exchange_fee_per_lot",
    "rfq_fee_per_lot",
    "terminal_half_spread_ticks",
    "terminal_fee_per_lot",
    "action_latency_us",
    "feed_latency_us",
    "max_actions_per_batch",
    "master_seed",
)


class Round1Config(BaseModel):
    """Immutable configuration for a Round 1 simulation session."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = "1.0.0"
    instrument_id: str = "SIM_EQ_01"
    initial_mid_ticks: int = 10000
    min_mid_ticks: int = 100
    update_interval_us: int = 100_000
    exchange_half_spread_ticks: int = 2
    exchange_depth_per_side: int = 20
    session_duration_us: int = 10_000_000
    rfq_interval_us: int = 250_000
    rfq_arrival_prob: float = 0.5
    rfq_ttl_us: int = 500_000
    rfq_min_qty: int = 1
    rfq_max_qty: int = 10
    rfq_reservation_spreads_ticks: tuple[int, ...] = (1, 2, 3, 4)
    tick_value: int = 10
    initial_cash: int = 100_000
    position_limit: int = 50
    max_order_qty: int = 25
    min_price_ticks: int = 1
    max_price_ticks: int = 1_000_000
    exchange_fee_per_lot: int = 1
    rfq_fee_per_lot: int = 0
    terminal_half_spread_ticks: int = 2
    terminal_fee_per_lot: int = 0
    action_latency_us: int = 1_000
    feed_latency_us: int = 1_000
    max_actions_per_batch: int = 32
    master_seed: int = 42

    @field_validator(*_INT_FIELDS, mode="before")
    @classmethod
    def _validate_strict_int(cls, value: Any, info: Any) -> int:
        return require_int(
            value,
            info.field_name,
            allow_zero=True,
            allow_negative=(info.field_name == "master_seed"),
        )

    @field_validator("rfq_reservation_spreads_ticks", mode="before")
    @classmethod
    def _validate_spreads(cls, value: Any) -> tuple[int, ...]:
        if isinstance(value, (str, bytes)):
            raise TypeError("rfq_reservation_spreads_ticks must be a sequence of ints")
        items = tuple(value)
        if not items:
            raise ValueError("rfq_reservation_spreads_ticks must not be empty")
        return tuple(
            require_int(item, "rfq_reservation_spreads_ticks[]", allow_zero=True)
            for item in items
        )

    @field_validator("rfq_arrival_prob")
    @classmethod
    def _validate_arrival_prob(cls, value: float) -> float:
        if not 0.0 <= value <= 1.0:
            raise ValueError(f"rfq_arrival_prob must be in [0, 1], got {value}")
        return value

    @model_validator(mode="after")
    def _validate_invariants(self) -> Round1Config:
        if self.action_latency_us < 1:
            raise ValueError("action_latency_us must be >= 1")
        if self.feed_latency_us < 0:
            raise ValueError("feed_latency_us must be >= 0")
        if self.exchange_half_spread_ticks < 1:
            raise ValueError("exchange_half_spread_ticks must be >= 1")
        if self.tick_value < 1:
            raise ValueError("tick_value must be >= 1")
        if self.position_limit < 1:
            raise ValueError("position_limit must be >= 1")
        if self.rfq_min_qty < 1:
            raise ValueError("rfq_min_qty must be >= 1")
        if self.rfq_max_qty < self.rfq_min_qty:
            raise ValueError("rfq_max_qty must be >= rfq_min_qty")
        if self.rfq_ttl_us <= 0:
            raise ValueError("rfq_ttl_us must be > 0")
        if self.session_duration_us <= 0:
            raise ValueError("session_duration_us must be > 0")
        if self.update_interval_us <= 0:
            raise ValueError("update_interval_us must be > 0")
        if self.rfq_interval_us <= 0:
            raise ValueError("rfq_interval_us must be > 0")
        if self.max_order_qty < 1:
            raise ValueError("max_order_qty must be >= 1")
        if self.max_actions_per_batch < 1:
            raise ValueError("max_actions_per_batch must be >= 1")
        if self.min_price_ticks < 1 or self.max_price_ticks < self.min_price_ticks:
            raise ValueError("price bounds must satisfy 1 <= min_price_ticks <= max_price_ticks")
        if self.min_mid_ticks <= self.exchange_half_spread_ticks:
            raise ValueError("min_mid_ticks must be > exchange_half_spread_ticks")
        if self.min_mid_ticks <= self.terminal_half_spread_ticks:
            raise ValueError("min_mid_ticks must be > terminal_half_spread_ticks")
        return self

    def config_hash(self) -> str:
        """Return SHA-256 hex digest of the canonical JSON representation."""
        canonical = json.dumps(
            self.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

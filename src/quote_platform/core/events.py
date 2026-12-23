from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .types import EventType, RecipientScope, require_int

JS_MAX_SAFE_INT = 2**53 - 1


def encode_js_safe(
    value: Any,
    *,
    stringify_fields: frozenset[str] = frozenset(),
) -> Any:
    """Recursively convert unsafe JS ints (or marked fields) to decimal strings."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return str(value) if abs(value) > JS_MAX_SAFE_INT else value
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if (
                k in stringify_fields
                and isinstance(v, int)
                and not isinstance(v, bool)
            ):
                out[k] = str(v)
            else:
                out[k] = encode_js_safe(v, stringify_fields=stringify_fields)
        return out
    if isinstance(value, (list, tuple)):
        return [encode_js_safe(item, stringify_fields=stringify_fields) for item in value]
    if isinstance(value, BaseModel):
        return encode_js_safe(
            value.model_dump(mode="json"),
            stringify_fields=stringify_fields,
        )
    return value


class Event(BaseModel):
    """Immutable canonical event envelope emitted by the simulation kernel."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = "1.0.0"
    run_id: str
    event_id: str
    sequence: int
    event_type: EventType
    event_ts: int
    available_ts: int
    instrument_id: str
    recipient_scope: RecipientScope
    recipient_id: str | None = None
    correlation_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("sequence", "event_ts", "available_ts", mode="before")
    @classmethod
    def _validate_strict_int(cls, value: Any, info: Any) -> int:
        return require_int(value, info.field_name, allow_zero=True, allow_negative=False)

    @model_validator(mode="after")
    def _validate_invariants(self) -> Event:
        if self.available_ts < self.event_ts:
            raise ValueError(
                f"available_ts ({self.available_ts}) must be >= event_ts ({self.event_ts})"
            )
        if self.recipient_scope is RecipientScope.PRIVATE and not self.recipient_id:
            raise ValueError("recipient_id is required when recipient_scope is PRIVATE")
        if self.recipient_scope is RecipientScope.PUBLIC and self.recipient_id is not None:
            raise ValueError("recipient_id must be None when recipient_scope is PUBLIC")
        return self

    def canonical_dict(self) -> dict[str, Any]:
        """Return canonical JSON-serializable representation (no wall-clock metadata)."""
        return self.model_dump(mode="json")


def canonical_event_hash(events: Iterable[Event]) -> str:
    """Return SHA-256 hex digest of an ordered sequence of canonical events."""
    payload = [event.canonical_dict() for event in events]
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

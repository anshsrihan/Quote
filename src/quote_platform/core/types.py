from __future__ import annotations

from enum import IntEnum, StrEnum
from typing import Any


def require_int(
    value: Any,
    name: str,
    *,
    allow_zero: bool = True,
    allow_negative: bool = False,
) -> int:
    """Validate that value is a plain int (rejecting bool, float, str, etc.)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int, got {type(value).__name__}")
    if not allow_negative and value < 0:
        raise ValueError(f"{name} must be non-negative, got {value}")
    if not allow_zero and value == 0:
        raise ValueError(f"{name} must be non-zero, got {value}")
    return value


class SessionState(StrEnum):
    CREATED = "CREATED"
    INITIALIZED = "INITIALIZED"
    RUNNING = "RUNNING"
    CLOSING = "CLOSING"
    SETTLED = "SETTLED"
    FINALIZED = "FINALIZED"


class Side(StrEnum):
    """Order/quote side. For RFQs, client BUY means dealer SELL; client SELL means dealer BUY."""

    BUY = "BUY"
    SELL = "SELL"

    @property
    def opposite(self) -> Side:
        return Side.SELL if self is Side.BUY else Side.BUY


class RFQState(StrEnum):
    OPEN = "OPEN"
    RESOLVED_FILLED = "RESOLVED_FILLED"
    RESOLVED_NO_TRADE = "RESOLVED_NO_TRADE"
    CANCELLED_AT_CLOSE = "CANCELLED_AT_CLOSE"


class Venue(StrEnum):
    RFQ = "RFQ"
    EXCHANGE = "EXCHANGE"
    TERMINAL_SETTLEMENT = "TERMINAL_SETTLEMENT"


class RecipientScope(StrEnum):
    PUBLIC = "PUBLIC"
    PRIVATE = "PRIVATE"


def recipient_scope_for(agent_id: str | None) -> RecipientScope:
    """Return PRIVATE when addressed to an agent id, else PUBLIC."""
    return RecipientScope.PRIVATE if agent_id is not None else RecipientScope.PUBLIC


class EventType(StrEnum):
    SESSION_STARTED = "SESSION_STARTED"
    MARKET_SNAPSHOT = "MARKET_SNAPSHOT"
    MARKET_UPDATE = "MARKET_UPDATE"
    RFQ_OPENED = "RFQ_OPENED"
    RFQ_CLOSED = "RFQ_CLOSED"
    SESSION_ENDED = "SESSION_ENDED"
    QUOTE_ACCEPTED = "QUOTE_ACCEPTED"
    QUOTE_REJECTED = "QUOTE_REJECTED"
    QUOTE_CANCELLED = "QUOTE_CANCELLED"
    QUOTE_EXPIRED = "QUOTE_EXPIRED"
    RFQ_OUTCOME = "RFQ_OUTCOME"
    ORDER_ACCEPTED = "ORDER_ACCEPTED"
    ORDER_REJECTED = "ORDER_REJECTED"
    FILL = "FILL"
    ORDER_EXPIRED = "ORDER_EXPIRED"
    RISK_SNAPSHOT = "RISK_SNAPSHOT"
    SETTLEMENT = "SETTLEMENT"


class ActionType(StrEnum):
    SUBMIT_QUOTE = "SUBMIT_QUOTE"
    REPLACE_QUOTE = "REPLACE_QUOTE"
    CANCEL_QUOTE = "CANCEL_QUOTE"
    DECLINE_RFQ = "DECLINE_RFQ"
    SUBMIT_IOC = "SUBMIT_IOC"


class RejectionCode(StrEnum):
    LATE = "LATE"
    INVALID = "INVALID"
    DUPLICATE = "DUPLICATE"
    UNKNOWN = "UNKNOWN"
    NONMARKETABLE = "NONMARKETABLE"
    RISK_REJECTED = "RISK_REJECTED"
    SESSION_CLOSED = "SESSION_CLOSED"
    RATE_LIMIT = "RATE_LIMIT"


class EventPriority(IntEnum):
    """Scheduling priority at equal simulation timestamps (lower runs first)."""

    CLOSING = 0
    MARKET_UPDATE = 10
    RFQ_OPEN = 20
    RFQ_RESOLVE = 30
    INBOUND_ACTION = 40
    DELIVERY = 50
    DECISION = 60
    FINALIZE = 70

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .types import ActionType, Side, require_int


class _BaseAction(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    action_id: str
    agent_id: str
    action_type: ActionType
    instrument_id: str
    submitted_ts: int

    @field_validator("submitted_ts", mode="before")
    @classmethod
    def _validate_submitted_ts(cls, value: Any) -> int:
        return require_int(value, "submitted_ts", allow_zero=True, allow_negative=False)


class SubmitQuote(_BaseAction):
    action_type: Literal[ActionType.SUBMIT_QUOTE] = ActionType.SUBMIT_QUOTE
    rfq_id: str
    price_ticks: int

    @field_validator("price_ticks", mode="before")
    @classmethod
    def _validate_price_ticks(cls, value: Any) -> int:
        return require_int(value, "price_ticks", allow_zero=False, allow_negative=False)


class ReplaceQuote(_BaseAction):
    action_type: Literal[ActionType.REPLACE_QUOTE] = ActionType.REPLACE_QUOTE
    rfq_id: str
    price_ticks: int

    @field_validator("price_ticks", mode="before")
    @classmethod
    def _validate_price_ticks(cls, value: Any) -> int:
        return require_int(value, "price_ticks", allow_zero=False, allow_negative=False)


class CancelQuote(_BaseAction):
    action_type: Literal[ActionType.CANCEL_QUOTE] = ActionType.CANCEL_QUOTE
    rfq_id: str


class DeclineRFQ(_BaseAction):
    action_type: Literal[ActionType.DECLINE_RFQ] = ActionType.DECLINE_RFQ
    rfq_id: str


class SubmitIOC(_BaseAction):
    action_type: Literal[ActionType.SUBMIT_IOC] = ActionType.SUBMIT_IOC
    side: Side
    qty: int
    limit_price_ticks: int

    @field_validator("qty", "limit_price_ticks", mode="before")
    @classmethod
    def _validate_positive_int(cls, value: Any, info: Any) -> int:
        return require_int(value, info.field_name, allow_zero=False, allow_negative=False)


AgentAction = Annotated[
    SubmitQuote | ReplaceQuote | CancelQuote | DeclineRFQ | SubmitIOC,
    Field(discriminator="action_type"),
]

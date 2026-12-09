from datetime import UTC, datetime
from math import isfinite
from typing import Annotated, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    JsonValue,
    StringConstraints,
    field_validator,
)

from app.domain import Status, WebhookResult

Identifier = Annotated[
    str, StringConstraints(strict=True, min_length=1, max_length=255)
]


def validate_json_value(value: JsonValue) -> None:
    """Reject JSON values that PostgreSQL JSONB cannot store."""
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("text must be valid UTF-8") from None
        if "\x00" in value:
            raise ValueError("NUL characters are unsupported")
    elif isinstance(value, list):
        for item in value:
            validate_json_value(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            validate_json_value(key)
            validate_json_value(item)
    elif isinstance(value, float) and not isfinite(value):
        raise ValueError("JSON numbers must be finite")


class WebhookEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: Identifier
    call_id: Identifier
    status: Status
    timestamp: datetime
    metadata: dict[str, JsonValue]

    @field_validator("event_id", "call_id")
    @classmethod
    def validate_identifier(cls: type[Self], value: str) -> str:
        validate_json_value(value)
        if not value.strip():
            raise ValueError("identifier must contain a non-whitespace character")
        return value

    @field_validator("timestamp", mode="before")
    @classmethod
    def normalize_timestamp(cls: type[Self], value: object) -> datetime:
        if not isinstance(value, str) or "T" not in value:
            raise ValueError("timestamp must be an ISO 8601 date-time with a timezone")
        try:
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo is None:
                raise ValueError
            return parsed.astimezone(UTC)
        except (ValueError, OverflowError):
            raise ValueError(
                "timestamp must be an ISO 8601 date-time with a timezone"
            ) from None

    @field_validator("metadata")
    @classmethod
    def validate_metadata(
        cls: type[Self], value: dict[str, JsonValue]
    ) -> dict[str, JsonValue]:
        validate_json_value(value)
        return value


class WebhookResponse(BaseModel):
    event_id: str
    call_id: str
    result: WebhookResult


class CallState(BaseModel):
    call_id: str
    status: Status
    last_event_id: str
    timestamp: datetime
    metadata: dict[str, JsonValue]

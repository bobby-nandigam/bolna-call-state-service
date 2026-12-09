from enum import StrEnum
from types import MappingProxyType


class Status(StrEnum):
    INITIATED = "initiated"
    RINGING = "ringing"
    IN_PROGRESS = "in-progress"
    COMPLETED = "completed"
    FAILED = "failed"


STATUS_RANK = MappingProxyType(
    {
        Status.INITIATED: 1,
        Status.RINGING: 2,
        Status.IN_PROGRESS: 3,
        Status.COMPLETED: 4,
        Status.FAILED: 4,
    }
)


class WebhookResult(StrEnum):
    STATE_UPDATED = "state_updated"
    EVENT_RECORDED = "event_recorded"
    DUPLICATE = "duplicate"


class EventIdConflict(Exception):
    """An existing event ID was submitted with a different payload."""

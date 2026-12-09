from datetime import UTC

from sqlalchemy import func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from app.domain import STATUS_RANK
from app.schemas import CallState, WebhookEvent
from app.tables import call_events, calls


def insert_event(connection: Connection, event: WebhookEvent) -> bool:
    statement = (
        insert(call_events)
        .values(
            event_id=event.event_id,
            call_id=event.call_id,
            status=event.status,
            event_timestamp=event.timestamp,
            metadata=event.metadata,
        )
        .on_conflict_do_nothing(index_elements=[call_events.c.event_id])
        .returning(call_events.c.event_id)
    )
    return connection.execute(statement).scalar_one_or_none() is not None


def matches_stored_event(connection: Connection, event: WebhookEvent) -> bool:
    columns = call_events.c
    # JSONB equality compares structure and distinguishes JSON booleans from numbers.
    statement = select(
        (columns.call_id == event.call_id)
        & (columns.status == event.status)
        & (columns.event_timestamp == event.timestamp)
        & (columns.metadata == event.metadata)
    ).where(columns.event_id == event.event_id)
    return bool(connection.execute(statement).scalar_one())


def advance_state(connection: Connection, event: WebhookEvent) -> bool:
    statement = insert(calls).values(
        call_id=event.call_id,
        status=event.status,
        status_rank=STATUS_RANK[event.status],
        last_event_id=event.event_id,
        last_event_timestamp=event.timestamp,
        metadata=event.metadata,
    )
    incoming = statement.excluded
    current = calls.c
    statement = statement.on_conflict_do_update(
        index_elements=[current.call_id],
        set_={
            "status": incoming.status,
            "status_rank": incoming.status_rank,
            "last_event_id": incoming.last_event_id,
            "last_event_timestamp": incoming.last_event_timestamp,
            "metadata": incoming.metadata,
            "updated_at": func.clock_timestamp(),
        },
        where=tuple_(
            incoming.status_rank, incoming.last_event_timestamp, incoming.last_event_id
        )
        > tuple_(
            current.status_rank, current.last_event_timestamp, current.last_event_id
        ),
    ).returning(current.call_id)
    return connection.execute(statement).scalar_one_or_none() is not None


def read_state(connection: Connection, call_id: str) -> CallState | None:
    columns = calls.c
    statement = select(
        columns.call_id,
        columns.status,
        columns.last_event_id,
        columns.last_event_timestamp,
        columns.metadata,
    ).where(columns.call_id == call_id)
    row = connection.execute(statement).one_or_none()
    if row is None:
        return None
    return CallState(
        call_id=row.call_id,
        status=row.status,
        last_event_id=row.last_event_id,
        timestamp=row.last_event_timestamp.astimezone(UTC),
        metadata=row.metadata,
    )

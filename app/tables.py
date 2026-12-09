from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    SmallInteger,
    Table,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB

schema = MetaData()

call_events = Table(
    "call_events",
    schema,
    Column("event_id", Text(collation="C"), primary_key=True),
    Column("call_id", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("event_timestamp", DateTime(timezone=True), nullable=False),
    Column("metadata", JSONB, nullable=False),
    Column(
        "received_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    ),
    CheckConstraint(
        "status IN ('initiated', 'ringing', 'in-progress', 'completed', 'failed')",
        name="call_events_status_check",
    ),
    CheckConstraint(
        "jsonb_typeof(metadata) = 'object'", name="call_events_metadata_check"
    ),
)
Index("call_events_call_id_idx", call_events.c.call_id)

calls = Table(
    "calls",
    schema,
    Column("call_id", Text, primary_key=True),
    Column("status", Text, nullable=False),
    Column("status_rank", SmallInteger, nullable=False),
    Column(
        "last_event_id",
        Text(collation="C"),
        ForeignKey("call_events.event_id"),
        nullable=False,
    ),
    Column("last_event_timestamp", DateTime(timezone=True), nullable=False),
    Column("metadata", JSONB, nullable=False),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    Column(
        "updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    CheckConstraint(
        "status_rank = CASE status WHEN 'initiated' THEN 1 WHEN 'ringing' THEN 2 "
        "WHEN 'in-progress' THEN 3 WHEN 'completed' THEN 4 WHEN 'failed' THEN 4 ELSE 0 END "
        "AND status_rank BETWEEN 1 AND 4",
        name="calls_status_rank_check",
    ),
    CheckConstraint("jsonb_typeof(metadata) = 'object'", name="calls_metadata_check"),
)

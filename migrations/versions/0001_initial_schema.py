"""Create the webhook event log and current call projection."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "call_events",
        sa.Column("event_id", sa.Text(collation="C"), primary_key=True),
        sa.Column("call_id", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("event_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata", JSONB(), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "status IN ('initiated', 'ringing', 'in-progress', 'completed', 'failed')",
            name="call_events_status_check",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(metadata) = 'object'", name="call_events_metadata_check"
        ),
    )
    op.create_index("call_events_call_id_idx", "call_events", ["call_id"])
    op.create_table(
        "calls",
        sa.Column("call_id", sa.Text(), primary_key=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("status_rank", sa.SmallInteger(), nullable=False),
        sa.Column(
            "last_event_id",
            sa.Text(collation="C"),
            sa.ForeignKey("call_events.event_id"),
            nullable=False,
        ),
        sa.Column("last_event_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata", JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "status_rank = CASE status WHEN 'initiated' THEN 1 WHEN 'ringing' THEN 2 "
            "WHEN 'in-progress' THEN 3 WHEN 'completed' THEN 4 WHEN 'failed' THEN 4 ELSE 0 END "
            "AND status_rank BETWEEN 1 AND 4",
            name="calls_status_rank_check",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(metadata) = 'object'", name="calls_metadata_check"
        ),
    )


def downgrade() -> None:
    op.drop_table("calls")
    op.drop_table("call_events")

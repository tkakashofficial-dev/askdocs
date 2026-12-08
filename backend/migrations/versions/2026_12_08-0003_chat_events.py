"""chat_events: one row per answered question (numbers only) for the stats page and daily cap.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "chat_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("route", sa.String(16), nullable=True),
        sa.Column("refused", sa.Boolean(), nullable=False),
        sa.Column("grounded", sa.Boolean(), nullable=True),
        sa.Column("error", sa.Boolean(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("first_token_ms", sa.Integer(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
    )
    op.create_index("ix_chat_events_created_at", "chat_events", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_chat_events_created_at", table_name="chat_events")
    op.drop_table("chat_events")

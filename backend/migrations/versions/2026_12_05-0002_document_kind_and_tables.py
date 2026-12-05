"""Documents can be PDFs or tables (CSV / Excel stored in DuckDB).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "documents", sa.Column("kind", sa.String(8), server_default="pdf", nullable=False)
    )
    op.add_column("documents", sa.Column("table_name", sa.String(64), nullable=True))
    op.add_column("documents", sa.Column("row_count", sa.Integer(), nullable=True))
    op.create_index("ix_documents_created_at", "documents", ["created_at"])  # for 24 h cleanup


def downgrade() -> None:
    op.drop_index("ix_documents_created_at", table_name="documents")
    op.drop_column("documents", "row_count")
    op.drop_column("documents", "table_name")
    op.drop_column("documents", "kind")

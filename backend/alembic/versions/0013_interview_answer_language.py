"""interview answer language (story 9 review F2)

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | Sequence[str] | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("interview_answers", sa.Column("language", sa.String(length=8), nullable=True))


def downgrade() -> None:
    op.drop_column("interview_answers", "language")

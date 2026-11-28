"""performance indexes from the OPD load test

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-18

See docs/performance.md (I-1 .. I-3). Plain CREATE INDEX: on a new or pilot-size install the
tables are small and the statements finish in well under a second. For a large existing
database, create the same indexes beforehand with CREATE INDEX CONCURRENTLY under the same
names; ``if_not_exists`` makes this migration skip them.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # I-1: AI job of a visit (review open, 5 s AI poll).
    op.create_index(
        "ix_jobs_encounter_created", "jobs", ["encounter_id", "created_at"], if_not_exists=True
    )
    # I-2: review queue.
    op.create_index(
        "ix_intake_reports_needs_rereview",
        "intake_reports",
        ["encounter_id"],
        postgresql_where=sa.text("status = 'needs_rereview'"),
        if_not_exists=True,
    )
    op.create_index(
        "ix_encounters_clinic_status", "encounters", ["clinic_id", "status"], if_not_exists=True
    )
    # I-3: unread badge and message threads.
    op.create_index(
        "ix_encounter_messages_clinic_created",
        "encounter_messages",
        ["clinic_id", "created_at"],
        if_not_exists=True,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_encounter_messages_clinic_created", table_name="encounter_messages")
    op.drop_index("ix_encounters_clinic_status", table_name="encounters")
    op.drop_index("ix_intake_reports_needs_rereview", table_name="intake_reports")
    op.drop_index("ix_jobs_encounter_created", table_name="jobs")

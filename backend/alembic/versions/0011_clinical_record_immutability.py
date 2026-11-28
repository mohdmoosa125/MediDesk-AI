"""clinical record immutability triggers

Security audit 2026-11-25 F-03: append-only clinical rows were protected by application code
only, and the runtime database login can UPDATE/DELETE every table. These triggers make the
database refuse DELETE and TRUNCATE on clinical record tables, and refuse UPDATE of any column
except the few the application legitimately changes (supersede / void markers, turn status).
Like the audit-log trigger (0002), only a schema owner or superuser can remove them.

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-25
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# table -> columns the application may change after insert
PROTECTED_TABLES: dict[str, tuple[str, ...]] = {
    "intake_answers": ("superseded_by_id", "voided_at", "voided_by_id", "void_reason"),
    "interview_answers": ("superseded_by_id",),
    "interview_turns": ("status",),
    "consent_records": (),
    "intake_drafts": (),
    "report_versions": (),
    "clinical_reviews": (),
    "encounter_messages": (),
    "encounter_status_events": (),
}

ROW_FUNCTION = """
CREATE OR REPLACE FUNCTION medidesk_protect_clinical_row() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    allowed text[] := TG_ARGV;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'medidesk: rows of % are part of the clinical record and cannot be deleted',
            TG_TABLE_NAME USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF (to_jsonb(OLD) - allowed) IS DISTINCT FROM (to_jsonb(NEW) - allowed) THEN
        RAISE EXCEPTION 'medidesk: rows of % are part of the clinical record and cannot be changed',
            TG_TABLE_NAME USING ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN NEW;
END;
$$;
"""

TRUNCATE_FUNCTION = """
CREATE OR REPLACE FUNCTION medidesk_refuse_clinical_truncate() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'medidesk: % is part of the clinical record and cannot be truncated',
        TG_TABLE_NAME USING ERRCODE = 'insufficient_privilege';
END;
$$;
"""


def _args(columns: tuple[str, ...]) -> str:
    return ", ".join(f"'{column}'" for column in columns)


def upgrade() -> None:
    op.execute(ROW_FUNCTION)
    op.execute(TRUNCATE_FUNCTION)
    for table, allowed in PROTECTED_TABLES.items():
        op.execute(
            f"CREATE TRIGGER {table}_protect_row BEFORE UPDATE OR DELETE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION medidesk_protect_clinical_row({_args(allowed)})"
        )
        op.execute(
            f"CREATE TRIGGER {table}_refuse_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION medidesk_refuse_clinical_truncate()"
        )


def downgrade() -> None:
    for table in PROTECTED_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS {table}_refuse_truncate ON {table}")
        op.execute(f"DROP TRIGGER IF EXISTS {table}_protect_row ON {table}")
    op.execute("DROP FUNCTION IF EXISTS medidesk_refuse_clinical_truncate()")
    op.execute("DROP FUNCTION IF EXISTS medidesk_protect_clinical_row()")

"""Add columns the ORM models use but 001_initial never created

Without these, inserting incidents, investigation events, evidence, logs or
documents fails on any database built from migrations.

Revision ID: 002_sync_model_columns
Revises: 001_initial
"""

from alembic import op

revision = "002_sync_model_columns"
down_revision = "001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # IF NOT EXISTS keeps this safe on databases that were created via create_all()
    op.execute("ALTER TABLE incidents ADD COLUMN IF NOT EXISTS resolved_at TIMESTAMPTZ")
    op.execute("ALTER TABLE investigation_events ADD COLUMN IF NOT EXISTS tool_input JSON")
    op.execute("ALTER TABLE investigation_events ADD COLUMN IF NOT EXISTS tool_output JSON")
    op.execute("ALTER TABLE investigation_events ADD COLUMN IF NOT EXISTS duration_ms INTEGER")
    op.execute("ALTER TABLE logs ADD COLUMN IF NOT EXISTS trace_id VARCHAR(100)")
    op.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS version VARCHAR(50)")
    op.execute(
        "ALTER TABLE evidence ADD COLUMN IF NOT EXISTS hypothesis_id VARCHAR "
        "REFERENCES hypotheses(id) ON DELETE SET NULL"
    )


def downgrade() -> None:
    op.drop_column("evidence", "hypothesis_id")
    op.drop_column("documents", "version")
    op.drop_column("logs", "trace_id")
    op.drop_column("investigation_events", "duration_ms")
    op.drop_column("investigation_events", "tool_output")
    op.drop_column("investigation_events", "tool_input")
    op.drop_column("incidents", "resolved_at")

"""SPEC-004 domain & data-architecture alignment.

Revision ID: 0002_spec004_alignment
Revises: 0001_initial_schema
Create Date: 2026-12-07
"""

import sqlalchemy as sa

from alembic import op

revision = "0002_spec004_alignment"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("investigations") as batch_op:
        batch_op.add_column(sa.Column("checkpoint_thread_id", sa.String(128), nullable=True))
        batch_op.add_column(sa.Column("started_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "evaluation_results",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("scenario_id", sa.String(128), nullable=False, index=True),
        sa.Column("investigation_id", sa.String(128), nullable=False, index=True),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )


def downgrade() -> None:
    op.drop_table("evaluation_results")
    with op.batch_alter_table("investigations") as batch_op:
        batch_op.drop_column("completed_at")
        batch_op.drop_column("started_at")
        batch_op.drop_column("checkpoint_thread_id")

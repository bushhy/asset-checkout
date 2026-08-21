"""add shared authentication attempts

Revision ID: 0002_auth_attempts
Revises: 0001_baseline
Create Date: 2026-08-21

"""

from alembic import op
import sqlalchemy as sa


revision = "0002_auth_attempts"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "auth_attempts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("auth_attempts", schema=None) as batch_op:
        batch_op.create_index(
            "ix_auth_attempts_key_time",
            ["key_hash", "attempted_at"],
            unique=False,
        )


def downgrade():
    with op.batch_alter_table("auth_attempts", schema=None) as batch_op:
        batch_op.drop_index("ix_auth_attempts_key_time")
    op.drop_table("auth_attempts")

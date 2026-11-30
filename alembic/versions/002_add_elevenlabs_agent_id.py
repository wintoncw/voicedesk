"""Add elevenlabs_agent_id to call_logs.

Revision ID: 002
Revises: 001
Create Date: 2026-11-30

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "call_logs",
        sa.Column("elevenlabs_agent_id", sa.String(100), nullable=True, index=True),
    )
    op.create_index(
        "ix_call_logs_elevenlabs_agent_id",
        "call_logs",
        ["elevenlabs_agent_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_call_logs_elevenlabs_agent_id", table_name="call_logs")
    op.drop_column("call_logs", "elevenlabs_agent_id")

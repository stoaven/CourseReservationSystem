"""restore timestamp server default

恢复 NOT NULL 的 MODIFY COLUMN 把 DEFAULT CURRENT_TIMESTAMP 清掉了，
INSERT 不带时间戳会报 1364。

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-02
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COLUMNS = [
    ("member", "created_at"),
    ("member", "updated_at"),
    ("audit_log", "created_at"),
    ("audit_log", "updated_at"),
    ("boat_type", "created_at"),
    ("boat_type", "updated_at"),
    ("boat", "created_at"),
    ("boat", "updated_at"),
    ("boat_unavailability", "created_at"),
    ("boat_unavailability", "updated_at"),
    ("club_hours", "created_at"),
    ("club_hours", "updated_at"),
    ("club_hours_exception", "created_at"),
    ("club_hours_exception", "updated_at"),
    ("time_slot", "created_at"),
    ("time_slot", "updated_at"),
    ("coach_slot_state", "created_at"),
    ("coach_slot_state", "updated_at"),
    ("slot_boat_usage", "created_at"),
    ("slot_boat_usage", "updated_at"),
    ("booking_policy", "created_at"),
    ("booking_policy", "updated_at"),
    ("booking", "created_at"),
    ("booking", "updated_at"),
    ("announcement", "created_at"),
    ("announcement", "updated_at"),
    ("message", "created_at"),
    ("message", "updated_at"),
    ("announcement_read", "created_at"),
    ("announcement_read", "updated_at"),
]


def upgrade() -> None:
    for table, column in _COLUMNS:
        op.alter_column(
            table,
            column,
            existing_type=mysql.DATETIME(fsp=6),
            existing_nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP(6)"),
        )


def downgrade() -> None:
    for table, column in _COLUMNS:
        op.alter_column(
            table,
            column,
            existing_type=mysql.DATETIME(fsp=6),
            existing_nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP(6)"),
        )

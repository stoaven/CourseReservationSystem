"""timestamp microsecond precision

把时间列从 DATETIME(0) 改成 DATETIME(6)。

MySQL 的 DATETIME 默认秒精度且**四舍五入**：刚写入的 datetime.now() 可能被存成
比查询时刻还晚 0.5 秒，于是「发布时间 <= now()」这类过滤会把刚发布的记录
排除掉（公告板查不到刚发的公告就是这个问题）。

Revision ID: 59e880bea372
Revises: 1c6d55e5bb31
Create Date: 2026-12-02
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = "59e880bea372"
down_revision: Union[str, None] = "1c6d55e5bb31"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (表, 列) —— 所有时间列
_COLUMNS = [
    ("member", "created_at"),
    ("member", "updated_at"),
    ("member", "safety_confirmed_at"),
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
    ("booking", "checked_in_at"),
    ("announcement", "created_at"),
    ("announcement", "updated_at"),
    ("announcement", "published_at"),
    ("message", "created_at"),
    ("message", "updated_at"),
    ("message", "read_at"),
    ("announcement_read", "created_at"),
    ("announcement_read", "updated_at"),
    ("announcement_read", "read_at"),
]


def upgrade() -> None:
    for table, column in _COLUMNS:
        op.alter_column(
            table,
            column,
            existing_type=mysql.DATETIME(),
            type_=mysql.DATETIME(fsp=6),
        )


def downgrade() -> None:
    for table, column in _COLUMNS:
        op.alter_column(
            table,
            column,
            existing_type=mysql.DATETIME(fsp=6),
            type_=mysql.DATETIME(),
        )

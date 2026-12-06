"""add boat seat booking

座位级拼艇改造：
- Booking 加 seat_no（座位号），取消后置空
- 唯一索引 uq_booking_slot_boat → uq_booking_slot_boat_seat (slot, boat, seat)
- 教练唯一索引 uq_booking_coach_slot → uq_booking_coach_slot_boat (coach, slot, boat)
- 新表 slot_boat_state：时段×艇的组状态（属性/教练/教练位号）
- slot_boat_usage 容量口径从艇数改为座位数（× 座位数）

Revision ID: c80aee5bb0a1
Revises: f6a7b8c9d0e1
Create Date: 2026-12-07 02:27:14.315061
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

from app.models.base import DateTime6

revision: str = 'c80aee5bb0a1'
down_revision: Union[str, None] = 'f6a7b8c9d0e1'
branch_labels: Union[str, Sequence[str]] = None
depends_on: Union[str, Sequence[str]] = None


def upgrade() -> None:
    # -- Booking.seat_no：座位号。取消后置空；存量 active 预约按整艇占座记 1
    op.add_column(
        "booking",
        sa.Column("seat_no", sa.Integer(), nullable=True),
    )
    op.execute("UPDATE booking SET seat_no = 1 WHERE status != 'cancelled'")

    # -- 索引重建
    op.drop_constraint("uq_booking_slot_boat", "booking", type_="unique")
    op.create_unique_constraint(
        "uq_booking_slot_boat_seat", "booking", ["time_slot_id", "boat_id", "seat_no"]
    )
    # 教练唯一索引移除：教练-艇绑定由 slot_boat_state 承载，
    # 同艇同教练多名成员（私教组）是合法形态，服务层校验一教练一时段一艇
    op.drop_constraint("uq_booking_coach_slot", "booking", type_="unique")

    # -- slot_boat_state：时段×艇的组状态（手工写 DATETIME(6) + CURRENT_TIMESTAMP(6)，
    #    避免 autogenerate 丢 server_default 的已知坑）
    op.create_table(
        "slot_boat_state",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "time_slot_id",
            sa.Integer(),
            sa.ForeignKey("time_slot.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "boat_id",
            sa.Integer(),
            sa.ForeignKey("boat.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("nature", sa.String(length=8), nullable=False),
        sa.Column("coach_id", sa.Integer(), nullable=True),
        sa.Column("coach_position", sa.String(length=8), nullable=True),
        sa.Column(
            "created_at", DateTime6, server_default=sa.text("CURRENT_TIMESTAMP(6)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at", DateTime6, server_default=sa.text("CURRENT_TIMESTAMP(6)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["coach_id"],
            ["member.id"],
            name=op.f("fk_slot_boat_state_coach_id_member"),
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint(
            "time_slot_id", "boat_id", name="uq_slot_boat_state"
        ),
    )

    # -- 容量口径：艇数 → 座位数（× seat_count）
    op.execute(
        """
        UPDATE slot_boat_usage u
        JOIN boat_type bt ON bt.id = u.boat_type_id
        SET u.capacity = u.capacity * bt.seat_count
        """
    )


def downgrade() -> None:
    op.execute(
        """
        UPDATE slot_boat_usage u
        JOIN boat_type bt ON bt.id = u.boat_type_id
        SET u.capacity = FLOOR(u.capacity / GREATEST(bt.seat_count, 1))
        """
    )
    op.drop_table("slot_boat_state")
    # 旧 uq_booking_coach_slot 不重建：转化后的数据形态已不兼容旧约束
    op.drop_constraint("uq_booking_slot_boat_seat", "booking", type_="unique")
    op.drop_constraint("uq_booking_slot_boat_seat", "booking", type_="unique")
    op.create_unique_constraint(
        "uq_booking_slot_boat", "booking", ["time_slot_id", "boat_id"]
    )
    op.drop_column("booking", "seat_no")

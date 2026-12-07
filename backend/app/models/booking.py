"""预约单。自由训练与私教课是同一套机制的两种形式，区别仅在 coach_id 是否为空。"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, DateTime6, TimestampMixin


class Booking(Base, TimestampMixin):
    """一次预约对应一名会员在一条艇上的一个座位（座位级拼艇）。"""

    __tablename__ = "booking"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    time_slot_id: Mapped[int] = mapped_column(
        ForeignKey("time_slot.id", ondelete="RESTRICT"), nullable=False
    )
    boat_type_id: Mapped[int] = mapped_column(
        ForeignKey("boat_type.id", ondelete="RESTRICT"), nullable=False
    )
    # 取消后置空以释放艇位；原艇号留在 cancelled_boat_id 里备查
    boat_id: Mapped[int | None] = mapped_column(
        ForeignKey("boat.id", ondelete="RESTRICT"), nullable=True
    )
    # 座位号（1..艇型座位数）。取消后置空，唯一索引 (slot, boat, seat) 放行
    seat_no: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # 本条预约占用的座位单位数（提交时记录；取消按此释放，保证加减对称）
    seat_units: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="1", default=1
    )

    # 私教课的教练；自由训练为空
    coach_id: Mapped[int | None] = mapped_column(
        ForeignKey("member.id", ondelete="RESTRICT"), nullable=True
    )

    # 实际学员：会员时填会员 id，访客时为 NULL
    actual_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("member.id", ondelete="RESTRICT"), nullable=True
    )
    actual_name: Mapped[str] = mapped_column(String(64), nullable=False)
    actual_is_member: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    guest_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # 操作人（永远是有效会员）
    booked_by_user_id: Mapped[int] = mapped_column(
        ForeignKey("member.id", ondelete="RESTRICT"), nullable=False
    )
    is_proxy: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # booked / attended / absent / cancelled / adjusted
    status: Mapped[str] = mapped_column(String(16), default="booked", nullable=False)

    # 取消时保留原会员 id，使唯一索引 (time_slot_id, actual_user_id) 得以放行
    cancelled_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cancelled_boat_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cancelled_by: Mapped[int | None] = mapped_column(
        ForeignKey("member.id", ondelete="SET NULL"), nullable=True
    )

    # 核销
    checked_in_by: Mapped[int | None] = mapped_column(
        ForeignKey("member.id", ondelete="SET NULL"), nullable=True
    )
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime6, nullable=True)

    __table_args__ = (
        UniqueConstraint("time_slot_id", "actual_user_id", name="uq_booking_slot_user"),
        # 座位级唯一：一时段一艇一座位一条有效预约（取消后 boat/seat 置空放行）
        UniqueConstraint(
            "time_slot_id", "boat_id", "seat_no", name="uq_booking_slot_boat_seat"
        ),
        # 教练-艇绑定由 slot_boat_state 唯一承载；同艇同教练多名成员是合法形态，
        # 「一教练一时段一艇」由服务层校验，这里只保留普通索引
        Index("ix_booking_slot_status", "time_slot_id", "status"),
        Index("ix_booking_user", "actual_user_id", "status"),
        Index("ix_booking_coach", "coach_id", "time_slot_id"),
    )

    @property
    def kind(self) -> str:
        """训练形式：private 指定了教练，free 未指定。"""
        return "private" if self.coach_id is not None else "free"

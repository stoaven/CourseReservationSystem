"""可预约时间范围、时间片、教练档期与库存占用。"""

import datetime as dt

from sqlalchemy import (
    Boolean,
    Date,
    ForeignKey,
    Integer,
    String,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class ClubHours(Base, TimestampMixin):
    """俱乐部按星期几定义的可预约时间窗口。时长必须为 2 小时整数倍。

    valid_from / valid_to 是可选的生效日期范围（闭区间）：
    不填 = 长期有效；填了 = 只在该范围内的星期几生效。
    """

    __tablename__ = "club_hours"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # 0=周一 … 6=周日
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)
    start_time: Mapped[dt.time] = mapped_column(Time, nullable=False)
    end_time: Mapped[dt.time] = mapped_column(Time, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    valid_from: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    valid_to: Mapped[dt.date | None] = mapped_column(Date, nullable=True)

    __table_args__ = (
        UniqueConstraint("weekday", "start_time", name="uq_club_hours_window"),
    )


class ClubHoursException(Base, TimestampMixin):
    """按具体日期的例外：closed 关闭当日；extra 加开一个时段。"""

    __tablename__ = "club_hours_exception"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    # closed / extra
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    start_time: Mapped[dt.time | None] = mapped_column(Time, nullable=True)
    end_time: Mapped[dt.time | None] = mapped_column(Time, nullable=True)

    __table_args__ = (
        UniqueConstraint("date", "mode", "start_time", name="uq_club_hours_exception"),
    )


class Water(Base, TimestampMixin):
    """水域。俱乐部当前只有一个；保留是为了将来多水域。"""

    __tablename__ = "water"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)


class TimeSlot(Base, TimestampMixin):
    """可预约的 2 小时时间片，系统内唯一的时间单位。"""

    __tablename__ = "time_slot"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    water_id: Mapped[int | None] = mapped_column(
        ForeignKey("water.id", ondelete="RESTRICT"), nullable=True
    )
    date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    start_time: Mapped[dt.time] = mapped_column(Time, nullable=False)
    end_time: Mapped[dt.time] = mapped_column(Time, nullable=False)

    __table_args__ = (
        UniqueConstraint("date", "start_time", name="uq_time_slot_start"),
    )

    @property
    def starts_at(self) -> dt.datetime:
        return dt.datetime.combine(self.date, self.start_time)

    @property
    def ends_at(self) -> dt.datetime:
        return dt.datetime.combine(self.date, self.end_time)


class CoachSlotState(Base, TimestampMixin):
    """教练在某时间片的私教可约状态与在场状态。

    state:
      available   —— 在场且可约（默认，不入库即为该状态）
      present_only—— 在场但不可约
      absent      —— 不在场，既不接客也不点名
    """

    __tablename__ = "coach_slot_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    coach_id: Mapped[int] = mapped_column(
        ForeignKey("member.id", ondelete="CASCADE"), nullable=False
    )
    time_slot_id: Mapped[int] = mapped_column(
        ForeignKey("time_slot.id", ondelete="CASCADE"), nullable=False
    )
    state: Mapped[str] = mapped_column(String(16), default="available", nullable=False)
    # coach / admin
    source: Mapped[str] = mapped_column(String(16), default="coach", nullable=False)

    __table_args__ = (UniqueConstraint("coach_id", "time_slot_id", name="uq_coach_slot_state"),)


class SlotBoatUsage(Base, TimestampMixin):
    """某时间片某艇型的占用量与可用量（艇池在该时间片内的共享库存）。

    容量口径为座位：capacity = 该艇型在册可用艇数 × 座位数；
    used = 已占座位数（每名成员 1 座，教练位号为座位编号时再加 1 座）。
    """

    __tablename__ = "slot_boat_usage"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    time_slot_id: Mapped[int] = mapped_column(
        ForeignKey("time_slot.id", ondelete="CASCADE"), nullable=False
    )
    boat_type_id: Mapped[int] = mapped_column(
        ForeignKey("boat_type.id", ondelete="RESTRICT"), nullable=False
    )
    used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    __table_args__ = (
        UniqueConstraint("time_slot_id", "boat_type_id", name="uq_slot_boat_usage"),
    )


class SlotBoatState(Base, TimestampMixin):
    """某时间片某条艇的组预约状态：训练属性归属到艇，不随单条预约生灭。

    - nature: free=自由训练用艇 / private=私教课用艇
    - coach_id / coach_position: 私教课绑定的教练与教练位号（座位编号或 "follow" 跟船）
    - 属性固化：任一成员取消不改变；该艇该时段活跃预约归零时由服务层惰性清除
    - 艇长不落库：由该艇该时段最早的有效预约派生
    """

    __tablename__ = "slot_boat_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    time_slot_id: Mapped[int] = mapped_column(
        ForeignKey("time_slot.id", ondelete="CASCADE"), nullable=False
    )
    boat_id: Mapped[int] = mapped_column(
        ForeignKey("boat.id", ondelete="CASCADE"), nullable=False
    )
    nature: Mapped[str] = mapped_column(String(8), nullable=False)  # free / private
    coach_id: Mapped[int | None] = mapped_column(
        ForeignKey("member.id", ondelete="SET NULL"), nullable=True
    )
    # 座位编号（int 语义）或 "follow"；free 属性恒为 follow（无教练）
    coach_position: Mapped[str | None] = mapped_column(String(8), nullable=True)

    __table_args__ = (
        UniqueConstraint("time_slot_id", "boat_id", name="uq_slot_boat_state"),
    )


class BookingPolicy(Base, TimestampMixin):
    """约课策略参数。scope: free / private。"""

    __tablename__ = "booking_policy"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scope: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    # 最小提前预约小时数
    min_lead_hours: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    # 取消截止小时数；0 表示课次开始前任意时刻都可取消
    cancel_deadline_hours: Mapped[int] = mapped_column(Integer, default=4, nullable=False)
    # 最远可约天数
    max_horizon_days: Mapped[int] = mapped_column(Integer, default=14, nullable=False)
    allow_proxy: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    allow_guest: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # 课前提醒提前小时数
    remind_hours_before: Mapped[int] = mapped_column(Integer, default=2, nullable=False)

"""公告与消息。"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, DateTime6, TimestampMixin


class Announcement(Base, TimestampMixin):
    """俱乐部公告，人工撰写，面向范围可选。"""

    __tablename__ = "announcement"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    # all / by_boat_type / by_coach / members
    scope_type: Mapped[str] = mapped_column(String(24), default="all", nullable=False)
    scope_value: Mapped[str | None] = mapped_column(String(512), nullable=True)
    publisher_id: Mapped[int | None] = mapped_column(
        ForeignKey("member.id", ondelete="SET NULL"), nullable=True
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime6, nullable=True)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # 强提醒：会员下次登录时弹出覆盖层
    strong_alert: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class Message(Base, TimestampMixin):
    """系统消息，保证必达并计入未读数。"""

    __tablename__ = "message"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    member_id: Mapped[int] = mapped_column(
        ForeignKey("member.id", ondelete="CASCADE"), nullable=False
    )
    # announcement / booking_cancelled / private_cancelled / reschedule_offer
    # / booked / reminder / slot_full
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    ref_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime6, nullable=True)


class AnnouncementRead(Base, TimestampMixin):
    """会员对公告的已读状态。公告板上的未读圆点靠它。"""

    __tablename__ = "announcement_read"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    member_id: Mapped[int] = mapped_column(
        ForeignKey("member.id", ondelete="CASCADE"), nullable=False
    )
    announcement_id: Mapped[int] = mapped_column(
        ForeignKey("announcement.id", ondelete="CASCADE"), nullable=False
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime6, nullable=True)

    __table_args__ = (
        UniqueConstraint("member_id", "announcement_id", name="uq_announcement_read"),
    )

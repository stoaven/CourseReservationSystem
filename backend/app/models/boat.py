"""艇型目录与逐条艇台账。"""

import datetime as dt

from sqlalchemy import Date, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class BoatType(Base, TimestampMixin):
    """艇型目录。capacity 为该艇型的艇池条数，也是库存基准。"""

    __tablename__ = "boat_type"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # 1x / 2x / 2- / 4x / 4- / 8+
    code: Mapped[str] = mapped_column(String(8), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(32), nullable=False)
    seat_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    oar_count: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class Boat(Base, TimestampMixin):
    """逐条艇台账。"""

    __tablename__ = "boat"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    boat_type_id: Mapped[int] = mapped_column(
        ForeignKey("boat_type.id", ondelete="RESTRICT"), nullable=False
    )
    # in_service 表示仍在册可用；retired 表示已退役
    status: Mapped[str] = mapped_column(String(16), default="in_service", nullable=False)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)


class BoatUnavailability(Base, TimestampMixin):
    """单条艇在某日不可用（维修、器材损坏）。"""

    __tablename__ = "boat_unavailability"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    boat_id: Mapped[int] = mapped_column(
        ForeignKey("boat.id", ondelete="CASCADE"), nullable=False
    )
    date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (UniqueConstraint("boat_id", "date", name="uq_boat_unavailable_day"),)

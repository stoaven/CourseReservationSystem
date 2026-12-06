"""所有 ORM 模型的汇总出口。"""

from app.models.base import Base, TimestampMixin
from app.models.boat import Boat, BoatType, BoatUnavailability
from app.models.booking import Booking
from app.models.member import ROLE_ADMIN, ROLE_COACH, ROLE_GUEST, ROLE_MEMBER, AuditLog, Member
from app.models.message import Announcement, AnnouncementRead, Message
from app.models.scheduling import (
    BookingPolicy,
    ClubHours,
    ClubHoursException,
    CoachSlotState,
    SlotBoatState,
    SlotBoatUsage,
    TimeSlot,
    Water,
)

__all__ = [
    "Announcement",
    "AnnouncementRead",
    "AuditLog",
    "Base",
    "Boat",
    "BoatType",
    "BoatUnavailability",
    "Booking",
    "BookingPolicy",
    "ClubHours",
    "ClubHoursException",
    "CoachSlotState",
    "SlotBoatState",
    "Member",
    "Message",
    "ROLE_ADMIN",
    "ROLE_COACH",
    "ROLE_GUEST",
    "ROLE_MEMBER",
    "SlotBoatUsage",
    "TimeSlot",
    "TimestampMixin",
    "Water",
]

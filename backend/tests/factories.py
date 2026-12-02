"""测试用的数据工厂。"""

import datetime as dt

from sqlalchemy.orm import Session

from app.models import (
    Boat,
    BoatType,
    Booking,
    Member,
    SlotBoatUsage,
    TimeSlot,
)

FLEET = [
    ("1x", "单人双桨", 1, 2, 8),
    ("2x", "双人双桨", 2, 4, 5),
    ("2-", "双人单桨", 2, 2, 1),
    ("4x", "四人双桨", 4, 8, 2),
    ("4-", "四人单桨", 4, 4, 1),
    ("8+", "八人单桨", 8, 8, 2),
]


def make_boat_types(db: Session) -> dict[str, BoatType]:
    types = {}
    for order, (code, name, seats, oars, cap) in enumerate(FLEET):
        bt = BoatType(
            code=code, name=name, seat_count=seats, oar_count=oars, capacity=cap,
            display_order=order,
        )
        db.add(bt)
        types[code] = bt
    db.flush()
    return types


def make_boats(db: Session, types: dict[str, BoatType]) -> dict[tuple[str, int], Boat]:
    boats = {}
    seq = 1
    for code, _name, _seats, _oars, cap in FLEET:
        bt = types[code]
        for i in range(cap):
            boat = Boat(code=f"{code}-{i + 1:02d}", boat_type_id=bt.id, status="in_service")
            db.add(boat)
            boats[(code, i + 1)] = boat
        seq += 1
    db.flush()
    return boats


def make_member(db: Session, name="张三", phone="13800000001", is_coach=False, **kw) -> Member:
    kw.setdefault("ec_name", "紧急联系人")
    kw.setdefault("ec_phone_enc", "13600000000")
    if "role_bits" not in kw:
        from app.models import ROLE_COACH, ROLE_MEMBER

        kw["role_bits"] = ROLE_COACH if is_coach else ROLE_MEMBER
    m = Member(
        name=name,
        id_type="id_card",
        id_number_enc="enc",
        id_number_hash=f"hash-{phone}",
        phone=phone,
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2026, 12, 31),
        is_coach=is_coach,
        status="active",
        **kw,
    )
    db.add(m)
    db.flush()
    return m


def make_slot(
    db: Session,
    date: dt.date | None = None,
    start=dt.time(8, 0),
    end=dt.time(10, 0),
) -> TimeSlot:
    slot = TimeSlot(date=date or dt.date(2026, 3, 5), start_time=start, end_time=end)
    db.add(slot)
    db.flush()
    return slot


def make_usage(db: Session, slot: TimeSlot, types: dict[str, BoatType]) -> None:
    for bt in types.values():
        db.add(
            SlotBoatUsage(
                time_slot_id=slot.id, boat_type_id=bt.id, used=0, capacity=bt.capacity
            )
        )
    db.flush()


def make_booking(db: Session, **kw) -> Booking:
    b = Booking(**kw)
    db.add(b)
    db.flush()
    return b

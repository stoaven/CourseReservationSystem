"""初始化数据。

幂等：重复执行不产生重复数据。
    python -m app.seed
"""

import datetime as dt

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import session_scope
from app.models import Boat, BoatType, ClubHours, Water
from app.services import booking as booking_service
from app.services import scheduling as scheduling_service

# 现有艇池：1x×8  2x×5  2-×1  4x×2  4-×1  8+×2（各 9 位：#1~#8+cox） = 19 条
FLEET = [
    ("1x", "单人双桨", 1, 2, 8),
    ("2x", "双人双桨", 2, 4, 5),
    ("2-", "双人单桨", 2, 2, 1),
    ("4x", "四人双桨", 4, 8, 2),
    ("4-", "四人单桨", 4, 4, 1),
    ("8+", "八人单桨", 9, 8, 2),  # 9 = #1~#8 + 舵手位 cox
]

DEFAULT_WATER = "A 河道"

# 俱乐部可预约时间范围：上午 08:00-12:00，下午 13:30-17:30（均为 2 小时整数倍）
DEFAULT_WINDOWS = [
    (0, dt.time(8, 0), dt.time(12, 0)),
    (0, dt.time(13, 30), dt.time(17, 30)),
    (1, dt.time(8, 0), dt.time(12, 0)),
    (1, dt.time(13, 30), dt.time(17, 30)),
    (2, dt.time(8, 0), dt.time(12, 0)),
    (2, dt.time(13, 30), dt.time(17, 30)),
    (3, dt.time(8, 0), dt.time(12, 0)),
    (3, dt.time(13, 30), dt.time(17, 30)),
    (4, dt.time(8, 0), dt.time(12, 0)),
    (4, dt.time(13, 30), dt.time(17, 30)),
    (5, dt.time(8, 0), dt.time(12, 0)),
    (5, dt.time(13, 30), dt.time(17, 30)),
    (6, dt.time(8, 0), dt.time(12, 0)),
]


def seed_water(db: Session) -> Water:
    water = db.scalars(select(Water).where(Water.name == DEFAULT_WATER)).first()
    if water is None:
        water = Water(name=DEFAULT_WATER, note="俱乐部当前唯一水域")
        db.add(water)
        db.flush()
    return water


def seed_boat_types(db: Session) -> None:
    for order, (code, name, seats, oars, cap) in enumerate(FLEET):
        bt = db.scalars(select(BoatType).where(BoatType.code == code)).first()
        if bt is None:
            bt = BoatType(
                code=code,
                name=name,
                seat_count=seats,
                oar_count=oars,
                capacity=cap,
                display_order=order,
            )
            db.add(bt)
            db.flush()
        elif bt.seat_count != seats:
            # 艇型定义以 FLEET 为准（如 8+ 增加 9 位：#1~#8+cox）：
            # 已存在的行同步座位数，随后统一重算库存
            bt.seat_count = seats
            db.flush()
        # 逐条艇台账
        for i in range(1, cap + 1):
            boat_code = f"{code}-{i:02d}"
            exists = db.scalars(select(Boat).where(Boat.code == boat_code)).first()
            if exists is None:
                db.add(
                    Boat(code=boat_code, boat_type_id=bt.id, status="in_service")
                )
    db.flush()
    # 库存条数由台账统计派生
    for bt in db.scalars(select(BoatType)).all():
        scheduling_service.recalc_boat_type_capacity(db, bt.id)
    db.flush()


def seed_club_hours(db: Session) -> None:
    for weekday, start, end in DEFAULT_WINDOWS:
        existing = db.scalars(
            select(ClubHours).where(
                ClubHours.weekday == weekday, ClubHours.start_time == start
            )
        ).first()
        if existing is None:
            db.add(
                ClubHours(weekday=weekday, start_time=start, end_time=end, enabled=True)
            )
    db.flush()


def seed_policies(db: Session) -> None:
    """约课策略初始值。"""
    free = booking_service.get_policy(db, "free")
    free.min_lead_hours = 2
    free.cancel_deadline_hours = 4
    free.max_horizon_days = 14
    free.allow_proxy = True
    free.allow_guest = True
    free.remind_hours_before = 2

    private = booking_service.get_policy(db, "private")
    private.min_lead_hours = 24
    private.cancel_deadline_hours = 24
    private.max_horizon_days = 14
    private.allow_proxy = True
    private.allow_guest = True
    private.remind_hours_before = 2
    db.flush()


def seed_slots(db: Session, days: int | None = None) -> int:
    return scheduling_service.generate_upcoming_slots(
        db, days or scheduling_service.DEFAULT_HORIZON_DAYS
    )


def seed_all(db: Session, days: int | None = None) -> dict:
    water = seed_water(db)
    seed_boat_types(db)
    seed_club_hours(db)
    seed_policies(db)
    created = seed_slots(db, days)
    return {"water": water.name, "slots_created": created}


def main() -> None:
    with session_scope() as db:
        result = seed_all(db)
        boats = db.query(Boat).count()
        types = db.query(BoatType).count()
        print(
            f"初始化完成：水域 {result['water']}，艇型 {types} 种，艇 {boats} 条，"
            f"新增时间片 {result['slots_created']} 条"
        )


if __name__ == "__main__":
    main()

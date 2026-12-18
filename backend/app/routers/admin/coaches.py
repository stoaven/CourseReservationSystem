"""管理端：教练档期与在场。"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import ok
from app.models import Member
from app.schemas.admin import BulkPresence, CoachSlotStateUpdate
from app.security.auth import current_staff_api
from app.services import scheduling as scheduling_service

router = APIRouter(tags=["管理端-教练档期"])


@router.post("/coaches/{coach_id}/presence")
def set_presence(
    coach_id: int,
    payload: BulkPresence,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """按日期批量设置某教练是否在场。"""
    count = scheduling_service.bulk_set_presence(
        db, payload.date, [coach_id], payload.present
    )
    db.commit()
    return ok({"updated": count})


@router.post("/coaches/bulk-presence")
def set_bulk_presence(
    payload: BulkPresence,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """按日期批量设置多名教练的到场状态。"""
    count = scheduling_service.bulk_set_presence(
        db, payload.date, payload.coach_ids, payload.present
    )
    db.commit()
    return ok({"updated": count})


@router.put("/coaches/{coach_id}/slots")
def set_coach_slot_state(
    coach_id: int,
    payload: CoachSlotStateUpdate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """管理员代改某教练在某时间片的状态（不在场会级联取消私教课）。"""
    result = scheduling_service.admin_set_coach_state(
        db, coach_id, payload.time_slot_id, payload.state
    )
    db.commit()
    return ok(
        {
            "state": scheduling_service.coach_state(db, coach_id, payload.time_slot_id),
            **result,
        }
    )

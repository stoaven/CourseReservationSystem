"""管理端：约课策略。"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import NotFound, ok
from app.models import Member
from app.schemas.admin import ApiOk, PolicyListResponse, PolicyUpdate, ScopeResponse
from app.security.auth import current_staff_api
from app.services import booking as booking_service

router = APIRouter(tags=["管理端-策略"])


@router.get("/policy", response_model=ApiOk[PolicyListResponse])
def get_policies(
    db: Session = Depends(get_db), staff: Member = Depends(current_staff_api)
):
    out = []
    for scope in ("free", "private"):
        p = booking_service.get_policy(db, scope)
        out.append(
            {
                "scope": p.scope,
                "min_lead_hours": p.min_lead_hours,
                "cancel_deadline_hours": p.cancel_deadline_hours,
                "max_horizon_days": p.max_horizon_days,
                "allow_proxy": p.allow_proxy,
                "allow_guest": p.allow_guest,
                "remind_hours_before": p.remind_hours_before,
            }
        )
    return ok({"items": out})


@router.put("/policy/{scope}", response_model=ApiOk[ScopeResponse])
def update_policy(
    scope: str,
    payload: PolicyUpdate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    if scope not in ("free", "private"):
        raise NotFound("策略范围只能是 free 或 private")
    p = booking_service.set_policy(db, scope, **payload.model_dump(exclude_none=True))
    db.commit()
    return ok({"scope": p.scope})

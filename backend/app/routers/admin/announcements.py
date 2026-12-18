"""管理端：公告。"""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import ok
from app.models import Announcement, Member
from app.routers.admin.deps import current_staff_api
from app.schemas.admin import (
    AnnouncementCreate,
    AnnouncementListResponse,
    AnnouncementUpdate,
    ApiOk,
    IdResponse,
)
from app.services import messages as message_service

router = APIRouter(tags=["管理端-公告"])


@router.get("/announcements", response_model=ApiOk[AnnouncementListResponse])
def read_announcements(db: Session = Depends(get_db), staff: Member = Depends(current_staff_api)):
    """全部公告，按发布时间倒序（未发布的排最后）。"""
    rows = db.execute(
        select(Announcement, Member.name)
        .outerjoin(Member, Member.id == Announcement.publisher_id)
        # MySQL 不支持 NULLS LAST，用两段排序表达同样的意思
        .order_by(Announcement.published_at.is_(None), Announcement.published_at.desc())
    ).all()
    items = [
        {
            "id": a.id,
            "title": a.title,
            "body": a.body,
            "scope_type": a.scope_type,
            "scope_value": a.scope_value,
            "pinned": a.pinned,
            "strong_alert": a.strong_alert,
            "published_at": a.published_at.isoformat() if a.published_at else None,
            "publisher_id": a.publisher_id,
            "publisher_name": publisher_name or "",
        }
        for a, publisher_name in rows
    ]
    return ok({"items": items})


@router.post("/announcements", response_model=ApiOk[IdResponse])
def create_announcement(
    payload: AnnouncementCreate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    ann = message_service.publish_announcement(
        db,
        title=payload.title,
        body=payload.body,
        publisher_id=staff.id,
        scope_type=payload.scope_type,
        scope_value=payload.scope_value,
        pinned=payload.pinned,
        strong_alert=payload.strong_alert,
    )
    db.commit()
    return ok({"id": ann.id})


@router.put("/announcements/{ann_id}", response_model=ApiOk[IdResponse])
def update_announcement(
    ann_id: int,
    payload: AnnouncementUpdate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """修改公告：发布时间与发布人不变。"""
    ann = message_service.get_announcement(db, ann_id)
    message_service.update_announcement(
        db,
        ann,
        title=payload.title,
        body=payload.body,
        scope_type=payload.scope_type,
        pinned=payload.pinned,
        strong_alert=payload.strong_alert,
    )
    db.commit()
    return ok({"id": ann.id})


@router.delete("/announcements/{ann_id}", response_model=ApiOk[None])
def delete_announcement(
    ann_id: int,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    message_service.delete_announcement(db, ann_id)
    db.commit()
    return ok(None)

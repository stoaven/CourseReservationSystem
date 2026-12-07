"""公告板与消息中心。"""

import datetime as dt

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import NotFound, ok
from app.models import Member, Message
from app.security.auth import current_member, optional_member
from app.services import messages as message_service

router = APIRouter(tags=["消息"])


class AnnouncementCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=128)
    body: str = Field(..., min_length=1)
    scope_type: str = "all"
    scope_value: str | None = None
    published_at: dt.datetime | None = None
    pinned: bool = False
    strong_alert: bool = False


@router.get("/announcements/unread-count")
def announcements_unread_count(
    db: Session = Depends(get_db),
    member: Member = Depends(optional_member),
):
    """公告板未读数（tabBar 红点用）。"""
    return ok({"unread": message_service.announcement_unread_count(db, member)})


@router.get("/announcements")
def list_announcements(
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    member: Member = Depends(optional_member),
):
    """公告板：登录后首屏。"""
    rows = message_service.visible_announcements(db, member)
    read_ids = (
        message_service.read_announcement_ids(db, member.id) if member else set()
    )
    items = []
    for a in rows[:limit]:
        publisher = db.get(Member, a.publisher_id) if a.publisher_id else None
        items.append(
            {
                "id": a.id,
                "title": a.title,
                "body": a.body,
                "pinned": a.pinned,
                "strong_alert": a.strong_alert,
                "scope_type": a.scope_type,
                "read_at": (
                    a.id in read_ids
                ),
                "published_at": a.published_at.isoformat() if a.published_at else None,
                "published_at_text": a.published_at.strftime("%Y-%m-%d %H:%M")
                if a.published_at
                else None,
                "publisher_name": publisher.name if publisher else "俱乐部",
            }
        )
    return ok({"items": items})


@router.post("/announcements")
def create_announcement(
    payload: AnnouncementCreate,
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """发布公告。"""
    if not member.is_coach:
        from app.errors import Forbidden

        raise Forbidden("只有教练或运营可以发布公告")
    ann = message_service.publish_announcement(
        db,
        title=payload.title,
        body=payload.body,
        publisher_id=member.id,
        scope_type=payload.scope_type,
        scope_value=payload.scope_value,
        published_at=payload.published_at,
        pinned=payload.pinned,
        strong_alert=payload.strong_alert,
    )
    db.commit()
    return ok({"id": ann.id})


@router.get("/messages")
def list_messages(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """我的消息。"""
    rows = message_service.list_messages(db, member.id, limit=limit, offset=offset)
    items = [
        {
            "id": m.id,
            "type": m.type,
            "title": m.title,
            "body": m.body,
            "ref_id": m.ref_id,
            "read_at": m.read_at.isoformat() if m.read_at else None,
            "created_at": m.created_at.isoformat(),
            "created_at_text": m.created_at.strftime("%Y-%m-%d %H:%M"),
        }
        for m in rows
    ]
    return ok({"items": items, "unread": message_service.unread_count(db, member.id)})


@router.get("/messages/unread-count")
def unread_count(
    db: Session = Depends(get_db), member: Member = Depends(current_member)
):
    return ok({"unread": message_service.unread_count(db, member.id)})


@router.post("/messages/{message_id}/read")
def read_message(
    message_id: int,
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    message_service.mark_read(db, member.id, message_id)
    db.commit()
    return ok({"read": True})


@router.delete("/messages/{message_id}")
def delete_message(
    message_id: int,
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """删除自己的一条消息（仅本人可见的行，物理删除）。"""
    msg = db.get(Message, message_id)
    if msg is None or msg.member_id != member.id:
        raise NotFound("消息不存在")
    db.delete(msg)
    db.commit()
    return ok({"deleted": True})


@router.post("/messages/read-all")
def read_all(
    db: Session = Depends(get_db), member: Member = Depends(current_member)
):
    count = message_service.mark_all_read(db, member.id)
    db.commit()
    return ok({"marked": count})


@router.post("/announcements/{announcement_id}/read")
def read_announcement(
    announcement_id: int,
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """标记公告已读。公告板上的未读圆点靠它。"""
    message_service.mark_announcement_read(db, member.id, announcement_id)
    db.commit()
    return ok({"read": True})

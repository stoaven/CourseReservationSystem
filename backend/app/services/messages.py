"""系统消息与公告。

系统消息保证必达：直接写 message 表并计入未读数，不依赖订阅消息授权。
"""

import datetime as dt

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import NotFound
from app.models import Announcement, AnnouncementRead, Member, Message

# 消息类型
BOOKING_CANCELLED = "booking_cancelled"
BOOKING_CONVERTED = "booking_converted"
BOOKING_MOVED = "booking_moved"
PRIVATE_CANCELLED = "private_cancelled"
RESCHEDULE_OFFER = "reschedule_offer"
BOOKED = "booked"
REMINDER = "reminder"
SLOT_FULL = "slot_full"


def create_system_message(
    db: Session,
    member_id: int,
    type_: str,
    title: str,
    body: str,
    ref_id: int | None = None,
) -> Message:
    msg = Message(
        member_id=member_id, type=type_, title=title, body=body, ref_id=ref_id
    )
    db.add(msg)
    db.flush()
    return msg


MESSAGE_RETENTION_DAYS = 7  # 个人消息保留期，过期由每日任务滚动清理


def purge_old_messages(db: Session, days: int = MESSAGE_RETENTION_DAYS) -> int:
    """删除超过保留期的个人消息，控制数据库体积。返回删除条数。

    无论已读未读一并无条件过期——超过 7 天的旧通知已无行动价值。
    """
    cutoff = dt.datetime.now() - dt.timedelta(days=days)
    deleted = db.query(Message).filter(Message.created_at < cutoff).delete()
    db.flush()
    return deleted


def unread_count(db: Session, member_id: int) -> int:
    return len(
        db.scalars(
            select(Message.id).where(
                Message.member_id == member_id, Message.read_at.is_(None)
            )
        ).all()
    )


def mark_read(db: Session, member_id: int, message_id: int) -> None:
    msg = db.get(Message, message_id)
    if msg is None or msg.member_id != member_id:
        return
    if msg.read_at is None:
        msg.read_at = dt.datetime.now()
        db.flush()


def mark_all_read(db: Session, member_id: int) -> int:
    msgs = db.scalars(
        select(Message).where(Message.member_id == member_id, Message.read_at.is_(None))
    ).all()
    now = dt.datetime.now()
    for m in msgs:
        m.read_at = now
    db.flush()
    return len(msgs)


def list_messages(db: Session, member_id: int, limit: int = 100, offset: int = 0):
    rows = db.scalars(
        select(Message)
        .where(Message.member_id == member_id)
        .order_by(Message.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return rows


# --------------------------------------------------------------------------
# 公告
# --------------------------------------------------------------------------
def publish_announcement(
    db: Session,
    *,
    title: str,
    body: str,
    publisher_id: int | None = None,
    scope_type: str = "all",
    scope_value: str | None = None,
    published_at: dt.datetime | None = None,
    pinned: bool = False,
    strong_alert: bool = False,
) -> Announcement:
    ann = Announcement(
        title=title,
        body=body,
        publisher_id=publisher_id,
        scope_type=scope_type,
        scope_value=scope_value,
        published_at=published_at or dt.datetime.now(),
        pinned=pinned,
        strong_alert=strong_alert,
    )
    db.add(ann)
    db.flush()
    return ann


def get_announcement(db: Session, ann_id: int) -> Announcement:
    ann = db.get(Announcement, ann_id)
    if ann is None:
        raise NotFound("公告不存在")
    return ann


def update_announcement(db: Session, ann: Announcement, **fields) -> Announcement:
    """编辑已发布公告（标题/正文/范围/置顶/强提醒）。发布时间不变。"""
    if fields.get("title") is not None:
        ann.title = fields["title"]
    if fields.get("body") is not None:
        ann.body = fields["body"]
    if fields.get("scope_type") is not None:
        ann.scope_type = fields["scope_type"]
    if fields.get("pinned") is not None:
        ann.pinned = fields["pinned"]
    if fields.get("strong_alert") is not None:
        ann.strong_alert = fields["strong_alert"]
    db.flush()
    return ann


def delete_announcement(db: Session, ann_id: int) -> None:
    ann = db.get(Announcement, ann_id)
    if ann is None:
        raise NotFound("公告不存在")
    db.delete(ann)
    db.flush()


def visible_announcements(db: Session, member: Member | None) -> list[Announcement]:
    """按会员可见范围筛选已发布的公告。置顶优先。"""
    now = dt.datetime.now()
    rows = db.scalars(
        select(Announcement)
        .where(Announcement.published_at.is_not(None), Announcement.published_at <= now)
        .order_by(Announcement.pinned.desc(), Announcement.published_at.desc())
    ).all()
    return [a for a in rows if _scope_matches(a, member)]


def _scope_matches(ann: Announcement, member: Member | None) -> bool:
    """公告可见范围。

    all          —— 全体
    by_coach     —— 仅教练
    members      —— 指定会员名单（scope_value 为逗号分隔的会员 id）
    by_boat_type —— 面向全体，但带艇型标签（scope_value 为艇型 code），供前端筛选
    """
    scope = ann.scope_type
    if scope in ("all", "by_boat_type"):
        return True
    if member is None:
        return False
    if scope == "by_coach":
        return member.is_coach
    if scope == "members":
        return str(member.id) in (ann.scope_value or "").split(",")
    return False


def mark_announcement_read(db: Session, member_id: int, announcement_id: int) -> None:
    """标记某条公告已读（幂等）。"""
    row = db.scalars(
        select(AnnouncementRead).where(
            AnnouncementRead.member_id == member_id,
            AnnouncementRead.announcement_id == announcement_id,
        )
    ).first()
    if row is None:
        row = AnnouncementRead(member_id=member_id, announcement_id=announcement_id)
        db.add(row)
    row.read_at = dt.datetime.now()
    db.flush()


def announcement_unread_count(db: Session, member: Member | None) -> int:
    """该会员可见且未读的公告数（用于 tabBar 红点）。"""
    if member is None:
        return 0
    read_ids = read_announcement_ids(db, member.id)
    rows = visible_announcements(db, member)
    return sum(1 for a in rows if a.id not in read_ids)


def read_announcement_ids(db: Session, member_id: int) -> set[int]:
    """该会员已读过的公告 id 集合。"""
    rows = db.scalars(
        select(AnnouncementRead.announcement_id).where(
            AnnouncementRead.member_id == member_id,
            AnnouncementRead.read_at.is_not(None),
        )
    ).all()
    return set(rows)

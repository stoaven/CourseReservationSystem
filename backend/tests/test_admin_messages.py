"""过期个人消息滚动清理。"""

from sqlalchemy import select

from tests.factories import make_member


def test_purge_old_messages_keeps_recent(db):
    """过期个人消息被清理，7 天内的保留。"""
    import datetime as dt

    from app.models import Message
    from app.services import messages as message_service

    member = make_member(db, phone="13800000901")
    db.commit()
    old = Message(
        member_id=member.id, type="booked", title="旧消息",
        body="9 天前", created_at=dt.datetime.now() - dt.timedelta(days=9),
    )
    recent = Message(
        member_id=member.id, type="booked", title="新消息", body="今天",
    )
    db.add_all([old, recent])
    db.commit()

    deleted = message_service.purge_old_messages(db, days=7)
    assert deleted >= 1
    remaining = db.scalars(
        select(Message).where(Message.member_id == member.id)
    ).all()
    assert [m.title for m in remaining] == ["新消息"]

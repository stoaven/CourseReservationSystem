

def test_delete_own_message(client, db):
    """左滑删除：本人消息可物理删除，他人消息不可越权。"""
    import pytest

    from app.errors import NotFound
    from app.services import messages as message_service
    from tests.factories import make_member

    a = make_member(db, name="甲", phone="13900000021")
    b = make_member(db, name="乙", phone="13900000022")
    db.commit()
    msg = message_service.create_system_message(
        db, a.id, "booking_cancelled", "你的预约已被取消", "正文", ref_id=None
    )
    db.commit()

    # 甲删除自己的消息：成功且行消失
    from app.routers.messages import delete_message

    delete_message(message_id=msg.id, db=db, member=a)
    db.commit()
    assert db.get(type(msg), msg.id) is None

    # 乙删除甲的消息：NotFound（越权拦截）
    msg2 = message_service.create_system_message(
        db, a.id, "booking_cancelled", "你的预约已被取消", "正文2", ref_id=None
    )
    db.commit()
    with pytest.raises(NotFound):
        delete_message(message_id=msg2.id, db=db, member=b)

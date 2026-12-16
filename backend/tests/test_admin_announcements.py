"""公告的编辑与删除（后台页面）。"""

import datetime as dt
import re

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import Announcement
from app.services import members as member_service
from app.services import messages as message_service


def _staff(db, phone="13900000888"):
    m = member_service.create_member(
        db,
        name="公告管理员",
        id_type="id_card",
        id_number="330106199001088888",
        phone=phone,
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
        is_coach=True,
        role_bits=7,
        password="s3cret-pass",
    )
    member_service.bind_openid(db, m, f"openid-{m.id}")
    db.commit()
    return m


def _login(client, phone="13900000888"):
    resp = client.post(
        "/admin/login",
        data={"phone": phone, "password": "s3cret-pass"},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_edit_and_delete_announcement(client: TestClient, db):
    staff = _staff(db)
    _login(client)
    ann = message_service.publish_announcement(
        db, title="原标题", body="原正文", publisher_id=staff.id, pinned=True
    )
    db.commit()

    # 列表页出现修改/删除入口
    resp = client.get("/admin/announcements")
    assert "修改" in resp.text and "删除" in resp.text
    assert f"/admin/announcements/{ann.id}/edit" in resp.text

    # 编辑页回填
    resp = client.get(f"/admin/announcements/{ann.id}/edit")
    assert resp.status_code == 200
    assert "原标题" in resp.text

    # 保存修改
    resp = client.post(
        f"/admin/announcements/{ann.id}/edit",
        data={"title": "新标题", "body": "新正文", "scope_type": "all",
              "pinned": "", "strong_alert": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    db.refresh(ann)
    assert ann.title == "新标题"
    assert ann.body == "新正文"
    assert ann.pinned is False  # 未勾选 → 取消置顶

    # 删除
    resp = client.post(
        f"/admin/announcements/{ann.id}/delete", follow_redirects=False
    )
    assert resp.status_code == 303
    assert db.scalars(select(Announcement)).all() == []


def test_announcement_forms_submit_without_leaving_the_page(client: TestClient, db):
    """发布与修改公告的表单页内提交：出错时正文不会被清掉。"""
    staff = _staff(db)
    _login(client)
    ann = message_service.publish_announcement(db, title="标题", body="正文", publisher_id=staff.id)
    db.commit()

    for path in ("/admin/announcements", f"/admin/announcements/{ann.id}/edit"):
        html = client.get(path).text
        assert len(re.findall(r"<form[^>]*data-inline-error", html)) == 1, path
        assert html.count("data-form-error hidden") == 1, path


def test_deleting_a_missing_announcement_shows_an_error_page(client: TestClient, db):
    _staff(db)
    _login(client)
    resp = client.post("/admin/announcements/99999/delete", follow_redirects=False)
    assert resp.status_code == 404
    assert resp.headers["content-type"].startswith("text/html")
    assert "公告不存在" in resp.text

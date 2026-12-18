"""管理端公告接口：列表排序、发布、修改（保留发布时间与发布人）、删除。"""

import datetime as dt

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import Announcement
from app.services import messages as message_service


def _view(a: Announcement, publisher_name: str) -> dict:
    return {
        "id": a.id,
        "title": a.title,
        "body": a.body,
        "scope_type": a.scope_type,
        "scope_value": a.scope_value,
        "pinned": a.pinned,
        "strong_alert": a.strong_alert,
        "published_at": a.published_at.isoformat() if a.published_at else None,
        "publisher_id": a.publisher_id,
        "publisher_name": publisher_name,
    }


def test_list_is_ordered_by_published_time_with_latest_first(admin_client: TestClient, db):
    old = message_service.publish_announcement(
        db, title="旧公告", body="旧", published_at=dt.datetime(2026, 1, 1, 9, 0)
    )
    new = message_service.publish_announcement(
        db, title="新公告", body="新", published_at=dt.datetime(2026, 2, 1, 9, 0), pinned=True
    )
    db.commit()

    data = admin_client.get("/api/admin/announcements").json()["data"]
    assert data == {"items": [_view(new, ""), _view(old, "")]}


def test_publish_then_edit_keeps_publisher_and_time(admin_client: TestClient, db, admin_staff):
    resp = admin_client.post(
        "/api/admin/announcements",
        json={
            "title": "通知",
            "body": "周六训练照常",
            "scope_type": "by_coach",
            "pinned": True,
            "strong_alert": True,
        },
    )
    assert resp.status_code == 200, resp.text
    ann = db.scalars(select(Announcement)).one()
    assert resp.json()["data"] == {"id": ann.id}
    assert ann.publisher_id == admin_staff.id
    assert ann.scope_type == "by_coach" and ann.scope_value is None
    assert ann.pinned is True and ann.strong_alert is True
    published_at, publisher_id = ann.published_at, ann.publisher_id

    item = admin_client.get("/api/admin/announcements").json()["data"]["items"][0]
    assert item == _view(ann, admin_staff.name)

    resp = admin_client.put(
        f"/api/admin/announcements/{ann.id}",
        json={
            "title": "改题",
            "body": "改正文",
            "scope_type": "all",
            "pinned": False,
            "strong_alert": False,
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"] == {"id": ann.id}
    db.refresh(ann)
    assert (ann.title, ann.body, ann.scope_type) == ("改题", "改正文", "all")
    assert ann.pinned is False and ann.strong_alert is False
    assert ann.published_at == published_at and ann.publisher_id == publisher_id


def test_publish_defaults_to_everyone_not_pinned(admin_client: TestClient, db):
    resp = admin_client.post("/api/admin/announcements", json={"title": "t", "body": "b"})
    assert resp.status_code == 200, resp.text
    ann = db.scalars(select(Announcement)).one()
    assert (ann.scope_type, ann.pinned, ann.strong_alert) == ("all", False, False)
    assert ann.published_at is not None


def test_delete_removes_announcement(admin_client: TestClient, db):
    ann = message_service.publish_announcement(db, title="待删", body="x")
    db.commit()
    resp = admin_client.delete(f"/api/admin/announcements/{ann.id}")
    assert resp.status_code == 200
    assert db.scalars(select(Announcement)).all() == []


def test_missing_announcement_is_404(admin_client: TestClient, db):
    resp = admin_client.put("/api/admin/announcements/99999", json={"title": "t", "body": "b"})
    assert resp.status_code == 404
    assert resp.json()["message"] == "公告不存在"
    resp = admin_client.delete("/api/admin/announcements/99999")
    assert resp.status_code == 404
    assert resp.json()["message"] == "公告不存在"

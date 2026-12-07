"""登录令牌。

小程序登录后拿到一个自签令牌，后续请求带 `Authorization: Bearer <token>`。
令牌内容为 member_id + openid + 过期时间，用 HMAC 签名，不引入额外依赖。
"""

import base64
import hashlib
import hmac
import json
import time

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.errors import Forbidden, Unauthorized
from app.models import Member

TOKEN_TTL_SECONDS = 30 * 24 * 3600
ADMIN_COOKIE = "rowing_admin"


def _secret() -> bytes:
    raw = get_settings().encryption_key or "dev-insecure-secret"
    return hashlib.sha256(f"token|{raw}".encode()).digest()


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def issue_token(member: Member) -> str:
    payload = {
        "mid": member.id,
        "oid": member.openid,
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    body = _b64e(json.dumps(payload, separators=(",", ":")).encode())
    sig = _b64e(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def parse_token(token: str) -> dict:
    try:
        body, sig = token.split(".", 1)
    except ValueError as exc:
        raise Unauthorized("令牌格式错误") from exc
    expected = _b64e(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected):
        raise Unauthorized("令牌签名无效")
    payload = json.loads(_b64d(body))
    if payload.get("exp", 0) < time.time():
        raise Unauthorized("登录已过期，请重新登录")
    return payload


def current_member(
    request: Request,
    db: Session = Depends(get_db),
) -> Member:
    """当前登录会员。教练与运营都通过这里拿到身份。"""
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        raise Unauthorized("缺少登录令牌")
    payload = parse_token(header[7:].strip())
    member = db.get(Member, payload["mid"])
    if member is None or member.status != "active":
        raise Unauthorized("会员身份不可用")
    return member


def current_coach(member: Member = Depends(current_member)) -> Member:
    """当前登录教练。角色不符用 403（前端不清登录态，仅提示）。"""
    if not member.is_coach:
        raise Forbidden("当前账号不是教练")
    return member


def current_staff(member: Member = Depends(current_member)) -> Member:
    """当前登录管理员（ROLE_ADMIN 位）。"""
    if not member.is_admin:
        raise Forbidden("没有管理端权限")
    return member


def optional_member(
    request: Request,
    db: Session = Depends(get_db),
) -> Member | None:
    """可选登录：没有令牌时返回 None，不报错。"""
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None
    try:
        payload = parse_token(header[7:].strip())
    except Unauthorized:
        return None
    return db.get(Member, payload["mid"])


def find_by_openid(db: Session, openid: str) -> Member | None:
    return db.scalars(select(Member).where(Member.openid == openid)).first()


def current_staff_page(
    request: Request,
    db: Session = Depends(get_db),
) -> Member:
    """管理后台页面用的身份：从 Cookie 里取令牌。

    服务端渲染的页面由浏览器直接打开，不带 Authorization 头，
    所以后台页面走 HttpOnly Cookie，API 仍走 Bearer 头。
    """
    from app.errors import Forbidden

    token = request.cookies.get(ADMIN_COOKIE, "")
    if not token:
        raise Unauthorized("请先登录管理后台")
    payload = parse_token(token)
    member = db.get(Member, payload["mid"])
    if member is None or member.status != "active" or not member.is_admin:
        raise Forbidden("没有管理端权限")
    return member

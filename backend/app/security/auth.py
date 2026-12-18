"""登录令牌。

小程序登录后拿到一个自签令牌，后续请求带 `Authorization: Bearer <token>`。
管理后台把同一个令牌放进 HttpOnly Cookie `rowing_admin`。
令牌内容为 member_id + openid + 过期时间 + 密码版本，用 HMAC 签名，不引入额外依赖。
密码版本让改密后的旧令牌立刻失效。
"""

import base64
import hashlib
import hmac
import json
import time

from fastapi import Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.errors import Forbidden, Unauthorized
from app.models import Member

TOKEN_TTL_SECONDS = 30 * 24 * 3600
TOKEN_VERSION = 2
ADMIN_COOKIE = "rowing_admin"
EXPIRED_MESSAGE = "登录已过期，请重新登录"


def _secret() -> bytes:
    raw = get_settings().encryption_key or "dev-insecure-secret"
    return hashlib.sha256(f"token|{raw}".encode()).digest()


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _password_version(member: Member) -> str:
    return hashlib.sha256((member.password_hash or "").encode()).hexdigest()[:12]


def issue_token(member: Member) -> str:
    payload = {
        "ver": TOKEN_VERSION,
        "mid": member.id,
        "oid": member.openid,
        "pv": _password_version(member),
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
        raise Unauthorized(EXPIRED_MESSAGE)
    return payload


def token_member(db: Session, token: str) -> Member:
    """令牌 → 会员。没有密码版本的旧令牌、改过密的令牌、账号已删除都算登录过期。"""
    payload = parse_token(token)
    if payload.get("ver") != TOKEN_VERSION:
        raise Unauthorized(EXPIRED_MESSAGE)
    member = db.get(Member, payload["mid"])
    if member is None or payload.get("pv") != _password_version(member):
        raise Unauthorized(EXPIRED_MESSAGE)
    return member


def current_member(
    request: Request,
    db: Session = Depends(get_db),
) -> Member:
    """当前登录会员。教练与运营都通过这里拿到身份。"""
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        raise Unauthorized("缺少登录令牌")
    member = token_member(db, header[7:].strip())
    if member.status != "active":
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
        return token_member(db, header[7:].strip())
    except Unauthorized:
        return None


def find_by_openid(db: Session, openid: str) -> Member | None:
    return db.scalars(select(Member).where(Member.openid == openid)).first()


def _cookie_or_bearer_member(request: Request, db: Session) -> Member:
    """后台身份：Cookie 优先，没有再读 Bearer。"""
    token = request.cookies.get(ADMIN_COOKIE, "")
    if token:
        try:
            return token_member(db, token)
        except Unauthorized:
            raise Unauthorized(EXPIRED_MESSAGE) from None
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        raise Unauthorized("请先登录管理后台")
    return token_member(db, header[7:].strip())


def _active_admin(member: Member) -> Member:
    if member.status != "active" or not member.is_admin:
        raise Forbidden("没有管理端权限")
    return member


def current_staff_api(
    request: Request,
    db: Session = Depends(get_db),
) -> Member:
    """管理端 JSON 接口用的身份：未登录 401 JSON，被禁用或无管理位 403。"""
    return _active_admin(_cookie_or_bearer_member(request, db))


def current_staff_page(
    request: Request,
    db: Session = Depends(get_db),
) -> Member:
    """管理后台页面用的身份：从 Cookie 里取令牌。

    服务端渲染的页面由浏览器直接打开，不带 Authorization 头，
    所以后台页面走 HttpOnly Cookie，API 仍走 Bearer 头。
    """
    token = request.cookies.get(ADMIN_COOKIE, "")
    if not token:
        raise Unauthorized("请先登录管理后台")
    try:
        member = token_member(db, token)
    except Unauthorized:
        raise Unauthorized(EXPIRED_MESSAGE) from None
    return _active_admin(member)


def set_admin_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        ADMIN_COOKIE,
        token,
        httponly=True,
        samesite="lax",
        max_age=TOKEN_TTL_SECONDS,
        secure=get_settings().admin_cookie_secure,
    )

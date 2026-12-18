"""管理端登录态：登录 / 当前操作人 / 登出。"""

import time

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import Unauthorized, ok
from app.models import Member
from app.schemas.admin import AdminLoginRequest, ApiOk, LoginResponse, MeResponse
from app.security.auth import ADMIN_COOKIE, current_staff_api, issue_token, set_admin_cookie
from app.security.login_limiter import (
    check_login_allowed,
    client_ip,
    record_login_failure,
    reset_login_failures,
)
from app.security.password import verify_password
from app.services import messages as message_service

router = APIRouter()

LOGIN_FAILED_MESSAGE = "手机号或密码不正确，或该账号没有管理权限"
LOGIN_DISABLED_MESSAGE = "该账号已被禁用，无法登录管理后台"


@router.post("/login", response_model=ApiOk[LoginResponse])
def login(
    body: AdminLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """手机号 + 密码登录，成功后把令牌写进 HttpOnly Cookie。

    管理员用密码登录后台即视为账号启用：pending_bind 自动转 active。已禁用、已注销的账号不发令牌。
    """
    ip = client_ip(request)
    now = time.monotonic()
    check_login_allowed(ip, now)
    member = db.scalars(select(Member).where(Member.phone == body.phone)).first()
    if (
        member is None
        or not member.is_admin
        or not verify_password(body.password, member.password_hash)
    ):
        record_login_failure(ip, now)
        raise Unauthorized(LOGIN_FAILED_MESSAGE)
    if member.status != "active":
        if member.status != "pending_bind":
            record_login_failure(ip, now)
            raise Unauthorized(LOGIN_DISABLED_MESSAGE)
        member.status = "active"
        db.commit()
    reset_login_failures(ip)
    set_admin_cookie(response, issue_token(member))
    return ok({"member": {"id": member.id, "name": member.name}})


@router.get("/me", response_model=ApiOk[MeResponse])
def me(
    staff: Member = Depends(current_staff_api),
    db: Session = Depends(get_db),
):
    return ok(
        {
            "id": staff.id,
            "name": staff.name,
            "unread": message_service.unread_count(db, staff.id),
        }
    )


@router.post("/logout", response_model=ApiOk[None])
def logout(response: Response):
    response.delete_cookie(ADMIN_COOKIE)
    return ok(None)

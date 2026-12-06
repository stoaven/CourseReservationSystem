"""登录与账号绑定。"""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import AppError, Forbidden, Unauthorized, ok
from app.models import Member
from app.schemas.member import LoginRequest
from app.security.auth import current_member, issue_token
from app.security.password import verify_password
from app.services import members as member_service
from app.services.wechat import code2session

router = APIRouter(prefix="/auth", tags=["账号"])


@router.post("/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    """微信登录。

    已绑定微信的老用户：code 换 openid 直接登录，无需再填手机号/密码。
    首次使用：手机号 + 登录密码（新会员默认 00000000，管理员可重置）匹配档案并绑定微信。
    不开放自助注册。
    """
    session_info = code2session(payload.code)
    openid = session_info["openid"]

    # 提交了手机号+密码：凭据优先。openid 直登仅在未提交凭据时生效，
    # 否则会出现「微信号绑过 A，用 B 的凭据却登上 A」的串号
    if payload.phone and payload.password:
        member = db.scalars(
            select(Member).where(Member.phone == payload.phone)
        ).first()
        # pending_bind 正是待绑定的目标状态，允许通过；只拒绝禁用/注销
        if (
            member is None
            or member.status in ("disabled", "cancelled")
            or not verify_password(payload.password, member.password_hash)
        ):
            raise Unauthorized("手机号或密码不正确")
        # 凭据已验证：该微信此前绑过其他会员时转移绑定（一个微信一个会员）
        old_holder = db.scalars(
            select(Member).where(Member.openid == openid)
        ).first()
        if old_holder is not None and old_holder.id != member.id:
            old_holder.openid = None
            db.flush()   # 会话可能关闭 autoflush，先落库再交由 bind_openid 校验
        member_service.bind_openid(db, member, openid)
        db.commit()
        return ok(
            {
                "token": issue_token(member),
                "member": member_service.member_view(member, role="member"),
                "auto": False,
            }
        )

    # 未提交凭据：已绑定微信的老用户 openid 直登
    bound = db.scalars(select(Member).where(Member.openid == openid)).first()
    if bound is not None:
        if bound.status == "disabled":
            raise Forbidden("该账号已被禁用，请联系俱乐部")
        if bound.status == "active":
            return ok(
                {
                    "token": issue_token(bound),
                    "member": member_service.member_view(bound, role="member"),
                    "auto": True,
                }
            )

    raise AppError(
        "该微信尚未绑定会员，请填写手机号与登录密码完成绑定",
        code=40102,
        http_status=400,
    )


@router.post("/logout")
def logout(member=Depends(current_member)):
    """令牌由客户端丢弃即可，服务端无需额外处理。"""
    return ok({"logged_out": True})

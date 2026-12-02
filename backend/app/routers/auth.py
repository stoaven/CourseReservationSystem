"""登录与账号绑定。"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import ok
from app.schemas.member import LoginRequest
from app.security.auth import current_member, issue_token
from app.services import members as member_service
from app.services.wechat import code2session

router = APIRouter(prefix="/auth", tags=["账号"])


@router.post("/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    """微信登录 + 档案匹配绑定。不开放自助注册。"""
    session_info = code2session(payload.code)
    openid = session_info["openid"]

    member = member_service.match_member(
        db, payload.phone, payload.id_number, payload.id_type
    )
    member_service.bind_openid(db, member, openid)
    db.commit()

    return ok(
        {
            "token": issue_token(member),
            "member": member_service.member_view(member, role="member"),
        }
    )


@router.post("/logout")
def logout(member=Depends(current_member)):
    """令牌由客户端丢弃即可，服务端无需额外处理。"""
    return ok({"logged_out": True})

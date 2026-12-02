"""会员侧接口。"""

import pathlib
import time

from fastapi import APIRouter, Depends, UploadFile
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import AppError, ok
from app.models import Member
from app.schemas.member import EmergencyContactUpdate, SelfProfileUpdate
from app.security.auth import current_member
from app.services import members as member_service

AVATAR_DIR = pathlib.Path(__file__).resolve().parents[2] / "media" / "avatars"
ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp"}
MAX_AVATAR_BYTES = 5 * 1024 * 1024

router = APIRouter(prefix="/members", tags=["会员"])


@router.get("/me")
def read_me(member: Member = Depends(current_member), db: Session = Depends(get_db)):
    return ok(
        {
            "member": member_service.member_view(member, role="member"),
            "is_coach": member.is_coach,
        }
    )


@router.post("/me/profile")
def update_profile(
    payload: EmergencyContactUpdate | SelfProfileUpdate | None = None,
    member: Member = Depends(current_member),
    db: Session = Depends(get_db),
):
    """成员自助维护：紧急联系人（原）或昵称与性别（新）。按字段区分。"""
    if payload is None:
        raise AppError("缺少要更新的字段", code=40000, http_status=400)
    if isinstance(payload, SelfProfileUpdate):
        member_service.update_self_profile(
            db,
            member,
            nickname=payload.nickname,
            gender=payload.gender,
            name=payload.name,
            phone=payload.phone,
            id_type=payload.id_type,
            id_number=payload.id_number,
            ec_name=payload.ec_name,
            ec_relation=payload.ec_relation,
            ec_phone=payload.ec_phone,
        )
    else:
        member_service.update_emergency_contact(
            db, member, payload.ec_name, payload.ec_relation, payload.ec_phone
        )
    db.commit()
    return ok({"member": member_service.member_view(member, role="member")})


@router.post("/me/avatar")
async def upload_avatar(
    file: UploadFile,
    member: Member = Depends(current_member),
    db: Session = Depends(get_db),
):
    """上传头像，存到服务器 /media/avatars/，返回可访问 URL。"""
    ext = pathlib.Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXT:
        raise AppError("仅支持 jpg / png / webp 图片", code=40000, http_status=400)
    content = await file.read()
    if len(content) > MAX_AVATAR_BYTES:
        raise AppError("图片不能超过 5MB", code=40000, http_status=400)

    AVATAR_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"{member.id}_{int(time.time())}{ext}"
    (AVATAR_DIR / filename).write_bytes(content)
    url = f"/media/avatars/{filename}"
    member.avatar_url = url
    db.commit()
    return ok({"avatar_url": url})


@router.post("/me/safety-confirm")
def safety_confirm(
    member: Member = Depends(current_member), db: Session = Depends(get_db)
):
    """确认水上活动安全须知。"""
    member_service.confirm_safety_notice(db, member)
    db.commit()
    return ok({"safety_confirmed": True})


@router.post("/me/cancel")
def cancel_account(
    member: Member = Depends(current_member), db: Session = Depends(get_db)
):
    """注销账号：保留考勤记录，脱敏并删除身份识别信息。"""
    member_service.cancel_member(db, member)
    db.commit()
    return ok({"cancelled": True})

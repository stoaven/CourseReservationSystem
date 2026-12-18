"""管理端：成员档案（列表脱敏、详情带审计）、新增 / 编辑 / 启用禁用。"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import AppError, ok
from app.models import AuditLog, Member
from app.routers.admin.deps import current_staff_api
from app.schemas.admin import (
    AdminMemberCreate,
    AdminMemberUpdate,
    ApiOk,
    AuditListResponse,
    IdResponse,
    MemberDetailResponse,
    MemberListResponse,
    MemberResponse,
    MemberStatusUpdate,
)
from app.services import members as member_service

router = APIRouter(prefix="/members", tags=["管理端-成员"])

ROLE_TAGS = [("1", "会员"), ("2", "教练"), ("4", "管理"), ("8", "散客（预留）")]
STATUS_TEXT = {"active": "正常", "disabled": "已禁用", "pending_bind": "待绑定"}


def member_summary(m: Member) -> dict:
    """列表 / 保存后的行视图：只带脱敏值，明文走带审计的详情接口。"""
    view = member_service.member_view(m, role="staff")
    for plaintext_key in ("id_number", "phone", "ec_phone"):
        view.pop(plaintext_key, None)
    bits = view["role_bits"] or 0
    view["role_tags"] = [label for value, label in ROLE_TAGS if bits & int(value)]
    view["id_type_text"] = member_service.ID_TYPES.get(m.id_type, m.id_type)
    view["status_text"] = STATUS_TEXT.get(m.status, m.status)
    # 带教练/管理位却仍是默认密码：列表里标出来，保存时服务层会要求改掉
    view["default_password"] = bool(bits & member_service.STAFF_ROLE_BITS) and (
        member_service.uses_default_password(m)
    )
    view["has_emergency_contact"] = bool(m.ec_name or m.ec_phone_enc)
    view["ec_phone_masked"] = view["ec_phone_masked"] or ""
    return view


def _member_detail(m: Member) -> dict:
    detail = member_summary(m)
    full = member_service.member_view(m, role="staff")
    detail.update({key: full[key] for key in ("phone", "id_number", "ec_phone")})
    return detail


@router.get("", response_model=ApiOk[MemberListResponse])
def list_members(
    q: str | None = Query(None, description="按姓名或手机号模糊查询"),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    stmt = select(Member)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Member.name.like(like), Member.phone.like(like)))
    rows = db.scalars(stmt.order_by(Member.id)).all()
    return ok({"items": [member_summary(m) for m in rows]})


@router.post("", response_model=ApiOk[IdResponse])
def create_member(
    payload: AdminMemberCreate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    member = member_service.create_member(
        db,
        name=payload.name,
        id_type=payload.id_type,
        id_number=payload.id_number,
        phone=payload.phone,
        ec_name=payload.ec_name,
        ec_relation=payload.ec_relation,
        ec_phone=payload.ec_phone,
        membership_start=payload.membership_start,
        membership_end=payload.membership_end,
        gender=payload.gender,
        role_bits=payload.role_bits,
        nickname=payload.nickname,
        avatar_url=payload.avatar_url,
        password=payload.password,
    )
    db.commit()
    return ok({"id": member.id})


@router.get("/{member_id}", response_model=ApiOk[MemberDetailResponse])
def read_member(
    member_id: int,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """查看成员完整档案（手机号、证件号、紧急联系电话的完整值）。

    供成员页的编辑弹窗回填使用（列表页只带脱敏值）：
    每次调用都写审计日志——点一次、留一次痕。
    """
    member = member_service.get_member(db, member_id)
    member_service.log_sensitive_access(
        db, staff, "member.view_id_number", member, "查看完整证件号"
    )
    db.commit()
    return ok({"member": _member_detail(member)})


@router.put("/{member_id}", response_model=ApiOk[MemberResponse])
def update_member(
    member_id: int,
    payload: AdminMemberUpdate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """编辑成员属性与有效期。手机号 / 证件号 / 紧急联系电话 / 密码留空即不修改。"""
    member = member_service.get_member(db, member_id)
    if payload.clear_ec:
        # 清除紧急联系人要显式勾选：留空不再等于清除
        contact = {"ec_name": "", "ec_relation": "", "ec_phone": ""}
    else:
        contact = {
            "ec_name": payload.ec_name,
            "ec_relation": payload.ec_relation,
            # 完整电话不在列表里（点开弹窗才拉取），留空表示不修改
            "ec_phone": payload.ec_phone or None,
        }
    member_service.admin_update_member(
        db,
        member,
        name=payload.name,
        phone=payload.phone,
        id_type=payload.id_type,
        id_number=payload.id_number,
        nickname=payload.nickname,
        gender=payload.gender,
        role_bits=payload.role_bits,
        avatar_url=payload.avatar_url,
        password=payload.password,
        **contact,
    )
    if payload.membership_start and payload.membership_end:
        member_service.set_membership(
            db, member_id, payload.membership_start, payload.membership_end
        )
    db.commit()
    return ok({"member": member_summary(member)})


@router.post("/{member_id}/status", response_model=ApiOk[MemberResponse])
def set_member_status(
    member_id: int,
    payload: MemberStatusUpdate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """立即禁用 / 启用成员：禁用后无法预约课程，也无法登录小程序。"""
    if payload.status not in ("active", "disabled"):
        raise AppError("未知的状态")
    member = member_service.get_member(db, member_id)
    if member.status != "cancelled":  # 已注销的不动
        member.status = payload.status
    db.commit()
    return ok({"member": member_summary(member)})


@router.get("/{member_id}/audit", response_model=ApiOk[AuditListResponse])
def member_audit(
    member_id: int,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """该会员的敏感信息访问记录。"""
    rows = db.scalars(
        select(AuditLog).where(AuditLog.target_member_id == member_id).order_by(AuditLog.id)
    ).all()
    return ok(
        {
            "items": [
                {
                    "id": r.id,
                    "action": r.action,
                    "operator_id": r.operator_id,
                    "detail": r.detail,
                    "created_at": r.created_at.isoformat(),
                }
                for r in rows
            ]
        }
    )

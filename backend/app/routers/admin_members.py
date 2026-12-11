"""管理端：会员档案与有效期。"""


from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import ok
from app.models import Member
from app.schemas.member import MemberCreate, MembershipUpdate, MemberUpdate
from app.security.auth import current_staff, current_staff_page
from app.services import members as member_service

router = APIRouter(prefix="/admin/members", tags=["管理端-会员"])


@router.get("")
def list_members(
    q: str | None = Query(None, description="按姓名或手机号模糊查询"),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff),
):
    stmt = select(Member)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Member.name.like(like), Member.phone.like(like)))
    rows = db.scalars(stmt.order_by(Member.id)).all()
    return ok(
        {
            "items": [
                member_service.member_view(m, role="staff")
                for m in rows
            ]
        }
    )


@router.post("")
def create_member(
    payload: MemberCreate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff),
):
    """新增会员档案。"""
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
        is_coach=payload.is_coach,
        gender=payload.gender,
        role_bits=payload.role_bits,
        nickname=payload.nickname,
        avatar_url=payload.avatar_url,
    )
    db.commit()
    return ok({"member": member_service.member_view(member, role="staff")})


class RevealRequest(BaseModel):
    member_ids: list[int] = Field(..., min_length=1, max_length=2000)


@router.post("/reveal")
def reveal_members(
    payload: RevealRequest,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    """批量展开完整手机号与证件号（成员列表表头的眼睛）。

    一次点击写一条批量审计，detail 记录全部目标成员 id。
    """
    rows = db.scalars(
        select(Member).where(Member.id.in_(payload.member_ids))
    ).all()
    found = db.scalars(
        select(Member.id).where(Member.id.in_(payload.member_ids))
    ).all()
    member_service.log_sensitive_access(
        db,
        staff,
        "member.batch_view_contact",
        staff,
        f"批量查看 {len(found)} 名成员完整手机号与证件号, ids={sorted(found)}",
    )
    db.commit()
    return ok(
        {
            "items": [
                {
                    "id": m.id,
                    "phone": m.phone,
                    "id_number": member_service.member_view(m, role="staff")["id_number"],
                }
                for m in rows
            ]
        }
    )


@router.get("/{member_id}")
def read_member(
    member_id: int,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    """查看成员完整档案（手机号、证件号、紧急联系电话的完整值）。

    供成员页的编辑弹窗回填使用（列表页只带脱敏值）：Cookie 鉴权（同源自动携带），
    每次调用都写审计日志——点一次、留一次痕。
    """
    member = member_service.get_member(db, member_id)
    member_service.log_sensitive_access(
        db, staff, "member.view_id_number", member, "查看完整证件号"
    )
    db.commit()
    return ok({"member": member_service.member_view(member, role="staff")})


@router.put("/{member_id}")
def update_member(
    member_id: int,
    payload: MemberUpdate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff),
):
    """管理端编辑成员属性（昵称/性别/权限/头像/紧急联系人）。"""
    member = member_service.get_member(db, member_id)
    member_service.admin_update_member(db, member, **payload.model_dump())
    db.commit()
    return ok({"member": member_service.member_view(member, role="staff")})


@router.put("/{member_id}/membership")
def update_membership(
    member_id: int,
    payload: MembershipUpdate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff),
):
    """设置会员资格有效期。"""
    member = member_service.set_membership(
        db, member_id, payload.membership_start, payload.membership_end
    )
    db.commit()
    return ok({"member": member_service.member_view(member, role="staff")})


@router.get("/{member_id}/audit")
def member_audit(
    member_id: int,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff),
):
    """该会员的敏感信息访问记录。"""
    from app.models import AuditLog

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

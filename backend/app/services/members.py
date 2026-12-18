"""会员服务：档案、资格有效期、绑定匹配、资料维护。"""

import datetime as dt

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import AppError, Conflict, NotFound
from app.models import ROLE_ADMIN, ROLE_COACH, ROLE_MEMBER, AuditLog, Member
from app.security.crypto import blind_index, decrypt, encrypt, mask_id_number, mask_phone
from app.security.password import hash_password, verify_password

ID_TYPES = {"id_card": "身份证", "passport": "护照"}


# --------------------------------------------------------------------------
# 档案
# --------------------------------------------------------------------------
DEFAULT_MEMBER_PASSWORD = "00000000"  # 普通会员默认登录密码（首次绑定微信时用）
# 教练/管理位：权限更大（点名、档期、PC 后台），这类账号不得停在默认密码上
STAFF_ROLE_BITS = ROLE_COACH | ROLE_ADMIN
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 64


def uses_default_password(member: Member) -> bool:
    """账号是否仍在使用默认密码（没设过密码的账号不算）。"""
    if not member.password_hash:
        return False
    return verify_password(DEFAULT_MEMBER_PASSWORD, member.password_hash)


def _password_hash_for(
    member: Member | None, role_bits: int, password: str | None
) -> str | None:
    """校验管理端设置的登录密码，返回新密码的哈希（None 表示不设置/不修改）。

    带教练/管理位的账号不能停在默认密码上：新建时（member 为 None）必须设置密码；
    编辑时账号若仍是默认密码，也要在这次保存里一并改掉。

    不合规属于参数错误（400），不是与现有数据冲突。
    """
    new_hash = None
    plain = (password or "").strip()
    if plain:
        if plain == DEFAULT_MEMBER_PASSWORD:
            raise AppError("登录密码不能使用默认密码")
        if not MIN_PASSWORD_LENGTH <= len(plain) <= MAX_PASSWORD_LENGTH:
            raise AppError(
                f"登录密码长度需在 {MIN_PASSWORD_LENGTH} 到 {MAX_PASSWORD_LENGTH} 位之间"
            )
        new_hash = hash_password(plain)
    if (
        role_bits & STAFF_ROLE_BITS
        and new_hash is None
        and (member is None or uses_default_password(member))
    ):
        raise AppError("带教练或管理权限的账号必须设置登录密码")
    return new_hash


def reset_safety_confirmations(db: Session) -> int:
    """每日例行：将所有会员的安全须知重置为未确认。返回涉及人数。"""
    count = (
        db.query(Member)
        .filter(Member.safety_confirmed_at.is_not(None))
        .update({Member.safety_confirmed_at: None})
    )
    db.flush()
    return count


def create_member(
    db: Session,
    *,
    name: str,
    id_type: str,
    id_number: str,
    phone: str,
    ec_name: str | None = None,
    ec_relation: str | None = None,
    ec_phone: str | None = None,
    membership_start: dt.date | None = None,
    membership_end: dt.date | None = None,
    is_coach: bool = False,
    gender: str | None = None,
    role_bits: int | None = None,
    nickname: str | None = None,
    avatar_url: str | None = None,
    password: str | None = None,
) -> Member:
    """新增会员档案。证件号唯一、手机号唯一。

    password 留空时用默认密码（仅限不带教练/管理位的账号）。
    """
    if id_type not in ID_TYPES:
        raise Conflict(f"不支持的证件类型：{id_type}")
    id_hash = blind_index(id_number, id_type)
    if id_hash is None:
        raise Conflict("证件号不能为空")
    if db.scalars(
        select(Member).where(Member.id_type == id_type, Member.id_number_hash == id_hash)
    ).first():
        raise Conflict("证件号已存在")
    if db.scalars(select(Member).where(Member.phone == phone)).first():
        raise Conflict("手机号已存在")

    bits = (
        role_bits
        if role_bits is not None
        else (ROLE_MEMBER | (ROLE_COACH if is_coach else 0))
    )
    password_hash = _password_hash_for(None, bits, password)

    member = Member(
        name=name,
        id_type=id_type,
        id_number_enc=encrypt(id_number),
        id_number_hash=id_hash,
        phone=phone,
        password_hash=password_hash or hash_password(DEFAULT_MEMBER_PASSWORD),
        ec_name=ec_name,
        ec_relation=ec_relation,
        ec_phone_enc=encrypt(ec_phone),
        membership_start=membership_start or dt.date.today(),
        membership_end=membership_end or (dt.date.today() + dt.timedelta(days=365)),
        role_bits=bits,
        nickname=nickname or name,  # 昵称默认与姓名相同
        avatar_url=avatar_url or None,
        gender=gender,
        status="pending_bind",
    )
    db.add(member)
    db.flush()
    return member


def get_member(db: Session, member_id: int) -> Member:
    member = db.get(Member, member_id)
    if member is None:
        raise NotFound("会员不存在")
    return member


def set_membership(
    db: Session, member_id: int, start: dt.date, end: dt.date
) -> Member:
    """设置会员资格有效期。"""
    if end < start:
        raise AppError("有效期结束日不能早于开始日")
    member = get_member(db, member_id)
    member.membership_start = start
    member.membership_end = end
    db.flush()
    return member


def match_member(
    db: Session, phone: str, id_number: str, id_type: str = "id_card"
) -> Member:
    """按「完整手机号 + 完整证件号」匹配已有档案。

    证件号加密存储，用盲索引精确匹配（不用解密全表比对）。
    姓名不能作为匹配依据（重名、生僻字）。
    不开放自助注册：匹配不到就报错，由俱乐部线下办理。
    """
    member = db.scalars(select(Member).where(Member.phone == phone)).first()
    if member is None:
        raise NotFound("没有找到对应的成员档案，请联系俱乐部办理")
    id_hash = blind_index((id_number or "").strip(), id_type)
    if id_hash is None or id_hash != member.id_number_hash or id_type != member.id_type:
        raise NotFound("证件号与档案不匹配，请联系俱乐部核对")
    return member


def _id_tail_matches(member: Member, tail: str) -> bool:
    plain = decrypt(member.id_number_enc) or ""
    return plain.endswith(tail)


def bind_openid(db: Session, member: Member, openid: str) -> Member:
    """绑定微信账号。一个微信只能绑定一个会员。"""
    existing = db.scalars(select(Member).where(Member.openid == openid)).first()
    if existing is not None and existing.id != member.id:
        raise Conflict("该微信账号已绑定其他会员")
    member.openid = openid
    if member.status == "pending_bind":
        member.status = "active"
    db.flush()
    return member


def update_emergency_contact(
    db: Session, member: Member, ec_name: str, ec_relation: str | None, ec_phone: str
) -> Member:
    member.ec_name = ec_name
    member.ec_relation = ec_relation
    member.ec_phone_enc = encrypt(ec_phone)
    db.flush()
    return member


def admin_update_member(
    db: Session,
    member: Member,
    *,
    name: str | None = None,
    phone: str | None = None,
    id_type: str | None = None,
    id_number: str | None = None,
    nickname: str | None = None,
    gender: str | None = None,
    role_bits: int | None = None,
    avatar_url: str | None = None,
    ec_name: str | None = None,
    ec_relation: str | None = None,
    ec_phone: str | None = None,
    password: str | None = None,
) -> Member:
    """管理端编辑成员属性。姓名、手机号、证件号可改（各自唯一）。

    password 留空不修改；保存后若账号带教练/管理位且仍是默认密码，会被拒绝。
    用户侧（update_self_profile）永远无法触碰权限与密码。
    """
    # 先校验再改字段：密码不合规时不留下改了一半的档案
    new_password_hash = _password_hash_for(
        member, member.role_bits if role_bits is None else role_bits, password
    )
    if name is not None and name.strip():
        member.name = name.strip()[:64]
    if phone is not None and phone.strip():
        new_phone = phone.strip()
        if new_phone != member.phone:
            taken = db.scalars(select(Member).where(Member.phone == new_phone)).first()
            if taken is not None and taken.id != member.id:
                raise Conflict(f"手机号 {new_phone} 已被其他成员使用")
            member.phone = new_phone
    if id_number is not None and id_number.strip():
        # 证件号改动：重算盲索引查重，重新加密存储
        new_id = id_number.strip()
        new_type = (id_type or member.id_type or "id_card").strip()
        new_hash = blind_index(new_id, new_type)
        if (new_type, new_hash) != (member.id_type, member.id_number_hash):
            taken = db.scalars(
                select(Member).where(
                    Member.id_type == new_type, Member.id_number_hash == new_hash
                )
            ).first()
            if taken is not None and taken.id != member.id:
                raise Conflict("证件号已被其他成员使用")
            member.id_type = new_type
            member.id_number_enc = encrypt(new_id)
            member.id_number_hash = new_hash
    if nickname is not None:
        member.nickname = nickname.strip()[:64] or member.name
    if gender in ("male", "female", "other", ""):
        member.gender = gender or None
    if role_bits is not None:
        member.role_bits = role_bits
    if avatar_url is not None:
        member.avatar_url = avatar_url or None
    if ec_name is not None:
        member.ec_name = ec_name or None
    if ec_relation is not None:
        member.ec_relation = ec_relation or None
    if ec_phone is not None:
        member.ec_phone_enc = encrypt(ec_phone) if ec_phone else None
    if new_password_hash:
        member.password_hash = new_password_hash
    db.flush()
    return member


def update_self_profile(
    db: Session,
    member: Member,
    *,
    nickname: str | None = None,
    gender: str | None = None,
    name: str | None = None,
    phone: str | None = None,
    id_type: str | None = None,
    id_number: str | None = None,
    ec_name: str | None = None,
    ec_relation: str | None = None,
    ec_phone: str | None = None,
) -> Member:
    """成员自助修改：昵称、性别、姓名、手机号、证件、紧急联系人。"""
    if nickname is not None:
        nickname = nickname.strip()
        if nickname:
            member.nickname = nickname[:64]
    if gender in ("male", "female", "other"):
        member.gender = gender
    if name is not None and name.strip():
        member.name = name.strip()[:64]
    if phone is not None and phone.strip():
        new_phone = phone.strip()
        if new_phone != member.phone:
            taken = db.scalars(select(Member).where(Member.phone == new_phone)).first()
            if taken is not None and taken.id != member.id:
                raise Conflict(f"手机号 {new_phone} 已被其他成员使用")
            member.phone = new_phone
    if id_number is not None and id_number.strip():
        new_id = id_number.strip()
        new_type = (id_type or member.id_type or "id_card").strip()
        new_hash = blind_index(new_id, new_type)
        if (new_type, new_hash) != (member.id_type, member.id_number_hash):
            taken = db.scalars(
                select(Member).where(
                    Member.id_type == new_type, Member.id_number_hash == new_hash
                )
            ).first()
            if taken is not None and taken.id != member.id:
                raise Conflict("证件号已被其他成员使用")
            member.id_type = new_type
            member.id_number_enc = encrypt(new_id)
            member.id_number_hash = new_hash
    if (ec_name is not None and ec_name.strip()) or (ec_phone is not None and ec_phone.strip()):
        # 紧急联系人：姓名与电话必须同时提供（安全兜底信息不完整会挡约课）
        if not (ec_name and ec_name.strip() and ec_phone and ec_phone.strip()):
            raise Conflict("紧急联系人姓名与电话需同时填写")
        member.ec_name = ec_name.strip()[:64]
        member.ec_relation = (ec_relation or "").strip()[:32] or None
        member.ec_phone_enc = encrypt(ec_phone.strip())
    db.flush()
    return member


def confirm_safety_notice(db: Session, member: Member) -> Member:
    member.safety_confirmed_at = dt.datetime.now()
    db.flush()
    return member


def cancel_member(db: Session, member: Member) -> Member:
    """注销：保留履约与考勤记录，但脱敏并删除身份识别信息。"""
    member.status = "cancelled"
    member.openid = None
    member.id_number_enc = ""
    member.id_number_hash = f"cancelled-{member.id}"
    member.ec_phone_enc = None
    db.flush()
    return member


# --------------------------------------------------------------------------
# 资格校验
# --------------------------------------------------------------------------
def is_membership_valid(member: Member, on_date: dt.date) -> bool:
    return member.membership_start <= on_date <= member.membership_end


def assert_booking_allowed(member: Member, on_date: dt.date) -> None:
    """约课前的资格校验：有效期覆盖预约日期、已确认安全须知、档案完整。

    紧急联系人是水上安全的兜底信息，缺失时不得下水（规格 membership-1）。
    """
    if member.status != "active":
        raise Conflict("该账号已被禁用或未激活，无法预约")
    if not member.is_member:
        raise Conflict("当前账号没有会员权限，无法预约")
    if not is_membership_valid(member, on_date):
        raise Conflict("会员资格已过期，无法预约")
    if member.safety_confirmed_at is None:
        raise Conflict("请先确认水上活动安全须知")
    if not member.ec_name or not member.ec_phone_enc:
        raise Conflict("请先在「我的资料」中补全紧急联系人信息")


# --------------------------------------------------------------------------
# 可见性裁剪
# --------------------------------------------------------------------------
def member_view(member: Member, *, role: str) -> dict:
    """按角色裁剪会员字段。

    role: member（本人）/ coach（教练）/ staff（运营）
    证件号只对本人与运营可见；教练侧一律脱敏。
    """
    plain_id = decrypt(member.id_number_enc) if member.id_number_enc else None
    plain_ec = decrypt(member.ec_phone_enc) if member.ec_phone_enc else None

    view = {
        "id": member.id,
        "name": member.name,
        "nickname": member.nickname or member.name,
        "gender": member.gender,
        "gender_text": {"male": "男", "female": "女", "other": "其他"}.get(member.gender, ""),
        "avatar_url": member.avatar_url,
        "role_bits": member.role_bits,
        "is_coach": member.is_coach,
        "is_admin": member.is_admin,
        "status": member.status,
        "membership_start": member.membership_start.isoformat(),
        "membership_end": member.membership_end.isoformat(),
        "safety_confirmed": member.safety_confirmed_at is not None,
        "ec_name": member.ec_name,
        "ec_relation": member.ec_relation,
    }

    if role == "staff":
        view.update(
            {
                "id_type": member.id_type,
                "id_number": plain_id,
                "id_number_masked": mask_id_number(plain_id),
                "phone": member.phone,
                "phone_masked": mask_phone(member.phone),
                "ec_phone": plain_ec,
                "ec_phone_masked": mask_phone(plain_ec),
            }
        )
    elif role == "member":
        view.update(
            {
                "id_type": member.id_type,
                "id_number": plain_id,
                "id_number_masked": mask_id_number(plain_id),
                "phone": member.phone,
                "phone_masked": mask_phone(member.phone),
                "ec_phone": plain_ec,
                "ec_phone_masked": mask_phone(plain_ec),
            }
        )
    else:  # coach
        view.update(
            {
                "phone_masked": mask_phone(member.phone),
                "ec_phone": plain_ec,
                "ec_phone_masked": mask_phone(plain_ec),
            }
        )
    return view


def log_sensitive_access(
    db: Session, operator: Member, action: str, target: Member, detail: str | None = None
) -> None:
    """敏感信息访问审计。"""
    db.add(
        AuditLog(
            operator_id=operator.id,
            action=action,
            target_member_id=target.id,
            detail=detail,
        )
    )
    db.flush()

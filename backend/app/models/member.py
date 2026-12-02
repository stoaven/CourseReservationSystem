"""会员与敏感字段。

权限用位掩码表达，一名成员可同时具备多种角色：
  ROLE_MEMBER = 1  会员（受年费有效期约束，可约课）
  ROLE_COACH  = 2  教练（点名、私教档期）
  ROLE_ADMIN  = 4  管理（PC 管理后台）
  ROLE_GUEST  = 8  散客（预留，暂不可自助）
例：教练兼管理 = 2 | 4 = 6。
"""

import datetime as dt

from sqlalchemy import Date, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, DateTime6, TimestampMixin

# 权限位
ROLE_MEMBER = 1
ROLE_COACH = 2
ROLE_ADMIN = 4
ROLE_GUEST = 8


class Member(Base, TimestampMixin):
    """年费会员。身份信息加密存储，证件号唯一。"""

    __tablename__ = "member"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    # 微信账号（绑定后写入，未绑定为 NULL）
    openid: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    unionid: Mapped[str | None] = mapped_column(String(64), nullable=True)

    name: Mapped[str] = mapped_column(String(64), nullable=False)
    # male / female / other；可空
    gender: Mapped[str | None] = mapped_column(String(8), nullable=True)

    # 证件：type 为 "id_card" / "passport"；number 加密存储，另存盲索引用于唯一约束
    id_type: Mapped[str] = mapped_column(String(16), nullable=False)
    id_number_enc: Mapped[str] = mapped_column(String(512), nullable=False)
    id_number_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    phone: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)

    # 紧急联系人（安全兜底信息）
    ec_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ec_relation: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ec_phone_enc: Mapped[str | None] = mapped_column(String(512), nullable=True)

    # 会员资格有效期
    membership_start: Mapped[dt.date] = mapped_column(Date, nullable=False)
    membership_end: Mapped[dt.date] = mapped_column(Date, nullable=False)

    # 权限位掩码（见文件头）。姓名是真实姓名，仅管理员可改
    role_bits: Mapped[int] = mapped_column(Integer, default=ROLE_MEMBER, nullable=False)
    # 昵称：管理员新增成员时默认与姓名相同，成员本人可改
    nickname: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # 头像链接（上传后指向 /media/avatars/ 下的文件）
    avatar_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    # 仅管理员/教练账号需要密码登录管理后台；普通会员走微信登录，不用密码
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # active / pending_bind / disabled / cancelled
    status: Mapped[str] = mapped_column(String(24), default="pending_bind", nullable=False)

    # 首次水上活动安全须知确认时间
    safety_confirmed_at: Mapped[dt.datetime | None] = mapped_column(DateTime6, nullable=True)

    @property
    def is_coach(self) -> bool:
        return bool(self.role_bits & ROLE_COACH)

    @is_coach.setter
    def is_coach(self, v: bool) -> None:
        """兼容旧构造代码：Member(is_coach=True) 等价于加上教练位。"""
        if self.role_bits is None:
            self.role_bits = 0
        if v:
            self.role_bits |= ROLE_COACH
        else:
            self.role_bits &= ~ROLE_COACH

    @property
    def is_admin(self) -> bool:
        return bool(self.role_bits & ROLE_ADMIN)

    @is_admin.setter
    def is_admin(self, v: bool) -> None:
        if self.role_bits is None:
            self.role_bits = 0
        if v:
            self.role_bits |= ROLE_ADMIN
        else:
            self.role_bits &= ~ROLE_ADMIN

    @property
    def is_member(self) -> bool:
        return bool(self.role_bits & ROLE_MEMBER)

    @is_member.setter
    def is_member(self, v: bool) -> None:
        if v:
            self.role_bits |= ROLE_MEMBER
        else:
            self.role_bits &= ~ROLE_MEMBER

    __table_args__ = (
        Index("ix_member_id_number", "id_type", "id_number_hash", unique=True),
        Index("ix_member_membership_end", "membership_end"),
    )


class AuditLog(Base, TimestampMixin):
    """运营查看敏感信息等敏感操作的审计记录。"""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    operator_id: Mapped[int | None] = mapped_column(
        ForeignKey("member.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target_member_id: Mapped[int | None] = mapped_column(
        ForeignKey("member.id", ondelete="SET NULL"), nullable=True
    )
    detail: Mapped[str | None] = mapped_column(String(512), nullable=True)

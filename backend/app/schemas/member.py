"""会员相关请求体。"""

import datetime as dt

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    code: str = Field(..., description="wx.login 返回的 code")
    # 首次绑定时必填（手机号 + 登录密码，新会员默认 00000000）；
    # 老用户自动登录可不带（按 openid 直接登录）
    phone: str | None = Field(None, max_length=32)
    password: str | None = Field(None, max_length=64, description="登录密码")


class SelfProfileUpdate(BaseModel):
    """成员自助可改字段：昵称、性别、姓名、手机号、证件、紧急联系人。

    身份字段（手机号/证件）带唯一性校验防冒用；
    紧急联系人为下水安全兜底信息，姓名与电话需同时填写。
    """

    nickname: str | None = Field(None, min_length=1, max_length=64)
    gender: str | None = Field(None, description="male / female / other")
    name: str | None = Field(None, min_length=1, max_length=64)
    phone: str | None = Field(None, min_length=6, max_length=32)
    id_number: str | None = Field(None, min_length=4, max_length=64)
    id_type: str | None = Field(None, description="id_card / passport")
    ec_name: str | None = Field(None, max_length=64)
    ec_relation: str | None = Field(None, max_length=32)
    ec_phone: str | None = Field(None, max_length=32)


class EmergencyContactUpdate(BaseModel):
    ec_name: str = Field(..., min_length=1, max_length=64)
    ec_relation: str | None = Field(None, max_length=32)
    ec_phone: str = Field(..., min_length=6, max_length=32)


class MemberCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    id_type: str = Field(..., description="id_card / passport")
    id_number: str = Field(..., min_length=4, max_length=64)
    phone: str = Field(..., min_length=6, max_length=32)
    ec_name: str | None = None
    ec_relation: str | None = None
    ec_phone: str | None = None
    membership_start: dt.date | None = None
    membership_end: dt.date | None = None
    is_coach: bool = False
    gender: str | None = Field(None, description="male / female / other")
    role_bits: int | None = Field(None, description="位掩码：1会员 2教练 4管理 8散客")
    nickname: str | None = Field(None, max_length=64)
    avatar_url: str | None = Field(None, max_length=512)
    # 留空用默认密码；带教练/管理位时必填（服务层校验）
    password: str | None = Field(None, max_length=64)


class MemberUpdate(BaseModel):
    """管理端编辑成员属性。姓名、证件号、手机号不可在此修改。"""

    nickname: str | None = Field(None, max_length=64)
    gender: str | None = Field(None, description="male / female / other")
    role_bits: int | None = Field(None, ge=0, le=15)
    avatar_url: str | None = Field(None, max_length=512)
    ec_name: str | None = None
    ec_relation: str | None = None
    ec_phone: str | None = None
    # 留空不修改
    password: str | None = Field(None, max_length=64)


class MembershipUpdate(BaseModel):
    membership_start: dt.date
    membership_end: dt.date


class IdNumberChangeRequest(BaseModel):
    id_type: str
    id_number: str = Field(..., min_length=4, max_length=64)

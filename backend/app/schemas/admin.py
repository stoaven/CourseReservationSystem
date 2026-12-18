"""管理端 JSON 接口的请求 / 响应模型。"""

import datetime as dt

from pydantic import BaseModel, Field


class AdminLoginRequest(BaseModel):
    phone: str = Field(..., min_length=6, max_length=32)
    password: str = Field(..., min_length=1, max_length=64)


class AdminMemberBrief(BaseModel):
    id: int
    name: str


class AdminLoginResponse(BaseModel):
    member: AdminMemberBrief


class AdminMeResponse(BaseModel):
    id: int
    name: str
    unread: int


# ---- 艇型与艇台账 ----


class BoatTypeUpdate(BaseModel):
    """库存条数由逐条艇台账统计派生，不接受直接修改。"""

    name: str | None = None
    display_order: int | None = None


class BoatCreate(BaseModel):
    # 空编号交给服务层判（要 409 而不是 422）
    code: str = Field(..., max_length=32)
    boat_type_id: int
    note: str | None = None


class BoatUpdate(BaseModel):
    code: str = Field(..., max_length=32)
    boat_type_id: int
    note: str | None = None
    status: str | None = Field(None, description="in_service / retired；不传不改")


class UnavailableRequest(BaseModel):
    date: str = Field(..., description="YYYY-MM-DD")
    # 长度在路由里判（要 400 而不是 422）
    reason: str | None = None


# ---- 成员 ----


class AdminMemberCreate(BaseModel):
    """新增成员。可选项留空时由服务层取默认值（昵称=姓名、权限=会员、有效期=今天起一年）。"""

    name: str
    phone: str
    id_type: str = "id_card"
    id_number: str
    nickname: str | None = None
    gender: str | None = Field(None, description="male / female / other")
    avatar_url: str | None = None
    role_bits: int | None = Field(None, ge=0, le=15)
    password: str | None = None
    ec_name: str | None = None
    ec_relation: str | None = None
    ec_phone: str | None = None
    membership_start: dt.date | None = None
    membership_end: dt.date | None = None


class AdminMemberUpdate(BaseModel):
    """编辑成员。手机号 / 证件号 / 紧急联系电话 / 密码留空即不修改；有效期只在起止都填时更新。"""

    name: str | None = None
    phone: str | None = None
    id_type: str | None = None
    id_number: str | None = None
    nickname: str | None = None
    gender: str | None = None
    avatar_url: str | None = None
    role_bits: int | None = Field(None, ge=0, le=15)
    password: str | None = None
    ec_name: str | None = None
    ec_relation: str | None = None
    ec_phone: str | None = None
    clear_ec: bool = False
    membership_start: dt.date | None = None
    membership_end: dt.date | None = None


class MemberStatusUpdate(BaseModel):
    status: str


# ---- 可预约时间范围 ----


class ClubHoursCreate(BaseModel):
    weekday: int = Field(..., ge=0, le=6)
    start_time: dt.time
    end_time: dt.time
    enabled: bool = True
    valid_from: dt.date | None = None
    valid_to: dt.date | None = None


class ExceptionCreate(BaseModel):
    date: dt.date
    mode: str = Field(..., description="closed / extra")
    start_time: dt.time | None = None
    end_time: dt.time | None = None


# ---- 教练档期 ----


class BulkPresence(BaseModel):
    # 日期用字符串接，格式错误在路由里转成 400
    date: str
    coach_ids: list[int] = Field(default_factory=list)
    present: bool = True


class CoachPresence(BaseModel):
    date: str
    present: bool = True


class CoachSlotStateUpdate(BaseModel):
    time_slot_id: int
    state: str


# ---- 公告 ----


class AnnouncementCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=128)
    body: str = Field(..., min_length=1)
    scope_type: str = "all"
    scope_value: str | None = Field(None, max_length=512)
    pinned: bool = False
    strong_alert: bool = False


class AnnouncementUpdate(BaseModel):
    """与旧编辑表单一致：整表提交，未勾选的置顶 / 强提醒即为取消。"""

    title: str = Field(..., min_length=1, max_length=128)
    body: str = Field(..., min_length=1)
    scope_type: str = "all"
    scope_value: str | None = Field(None, max_length=512)
    pinned: bool = False
    strong_alert: bool = False


# ---- 约课策略 ----


class PolicyUpdate(BaseModel):
    min_lead_hours: int | None = Field(None, ge=0)
    cancel_deadline_hours: int | None = Field(None, ge=0)
    max_horizon_days: int | None = Field(None, ge=1)
    allow_proxy: bool | None = None
    allow_guest: bool | None = None
    remind_hours_before: int | None = Field(None, ge=0)

"""管理端 JSON 接口的请求 / 响应模型。"""

import datetime as dt
from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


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


# ==== 响应 ====
# 前端用 openapi-typescript 生成类型：每个接口都挂 response_model，data 不能是匿名 dict。


class ApiOk(BaseModel, Generic[T]):
    code: int = 0
    message: str = "ok"
    data: T


class IdResponse(BaseModel):
    id: int


class CreatedResponse(BaseModel):
    created: int


class UpdatedResponse(BaseModel):
    updated: int


class StatusResponse(BaseModel):
    status: str


class ClearedResponse(BaseModel):
    cleared: bool


class ScopeResponse(BaseModel):
    scope: str


# ---- 登录 ----


class MeResponse(BaseModel):
    id: int
    name: str
    unread: int


class LoginResponse(BaseModel):
    member: AdminMemberBrief


# ---- 首页 ----


class SlotBrief(BaseModel):
    id: int
    date: str
    start_text: str
    end_text: str


class DashboardRow(BaseModel):
    id: int
    member_name: str
    course_type: str
    boat_type: str
    boat_code: str
    seat_no: int | None
    status: str
    status_text: str
    create_time: str


class DashboardGroup(BaseModel):
    slot: SlotBrief
    rows: list[DashboardRow]
    active_count: int
    cancelled_count: int


class DashboardStats(BaseModel):
    booking_count: int
    slot_count: int
    boat_count: int
    member_count: int
    unread: int


class DashboardResponse(BaseModel):
    stats: DashboardStats
    groups: list[DashboardGroup]
    slots: list[SlotBrief]


# ---- 艇 ----


class BoatTypeResponse(BaseModel):
    id: int
    code: str
    name: str
    seat_count: int
    oar_count: int
    capacity: int
    display_order: int


class BoatTypeListResponse(BaseModel):
    items: list[BoatTypeResponse]


class BoatResponse(BaseModel):
    id: int
    code: str
    boat_type_id: int
    boat_type_code: str | None
    status: str
    note: str | None


class BoatListResponse(BaseModel):
    items: list[BoatResponse]


class UnavailableItem(BaseModel):
    boat_id: int
    boat_code: str
    boat_type_code: str | None
    date: str
    reason: str | None
    bookings: int


class UnavailableListResponse(BaseModel):
    items: list[UnavailableItem]


class UnavailableSetResponse(BaseModel):
    boat_id: int
    date: str


# ---- 成员 ----


class MemberSummary(BaseModel):
    id: int
    name: str
    nickname: str
    gender: str | None
    gender_text: str
    avatar_url: str | None
    role_bits: int | None
    is_coach: bool
    is_admin: bool
    status: str
    membership_start: str
    membership_end: str
    safety_confirmed: bool
    ec_name: str | None
    ec_relation: str | None
    id_type: str
    id_number_masked: str | None
    phone_masked: str
    role_tags: list[str]
    id_type_text: str
    status_text: str
    default_password: bool
    has_emergency_contact: bool
    ec_phone_masked: str


class MemberDetail(MemberSummary):
    """详情：多出三个明文字段，只在带审计的接口里下发。"""

    phone: str
    id_number: str | None
    ec_phone: str | None


class MemberListResponse(BaseModel):
    items: list[MemberSummary]


class MemberResponse(BaseModel):
    member: MemberSummary


class MemberDetailResponse(BaseModel):
    member: MemberDetail


class AuditItem(BaseModel):
    id: int
    action: str
    operator_id: int | None
    detail: str | None
    created_at: str


class AuditListResponse(BaseModel):
    items: list[AuditItem]


# ---- 可预约时间范围 ----


class WindowView(BaseModel):
    id: int
    start_time: str
    end_time: str
    enabled: bool


class WeekdayGroup(BaseModel):
    weekday: int
    weekday_text: str
    windows: list[WindowView]
    enabled: bool


class DatedWindow(WindowView):
    weekday: int
    weekday_text: str
    valid_from: str | None
    valid_to: str | None


class ExceptionView(BaseModel):
    id: int
    date: str
    mode: str
    mode_text: str
    start_time: str | None
    end_time: str | None


class UpcomingSlot(BaseModel):
    id: int
    start_text: str
    end_text: str
    deletable: bool
    active_bookings: int


class SlotDay(BaseModel):
    date: str
    slots: list[UpcomingSlot]


class HoursResponse(BaseModel):
    weekly: list[WeekdayGroup]
    dated: list[DatedWindow]
    exceptions: list[ExceptionView]
    slot_days: list[SlotDay]


# ---- 教练档期 ----


class CoachBrief(BaseModel):
    id: int
    name: str


class CoachSlot(BaseModel):
    id: int
    start_text: str
    end_text: str


class CoachDay(BaseModel):
    date: str
    slots: list[CoachSlot]


class CoachesResponse(BaseModel):
    start: str
    end: str
    coaches: list[CoachBrief]
    days: list[CoachDay]
    # {教练 id: {时间片 id: 状态}}
    states: dict[str, dict[str, str]]
    # {教练 id: {时间片 id: 已预约的私教数}}，只列有预约的格子
    private_counts: dict[str, dict[str, int]]


class CoachStateResponse(BaseModel):
    state: str
    cancelled_count: int
    affected_members: int


# ---- 公告 ----


class AnnouncementItem(BaseModel):
    id: int
    title: str
    body: str
    scope_type: str
    scope_value: str | None
    pinned: bool
    strong_alert: bool
    published_at: str | None
    publisher_id: int | None
    publisher_name: str


class AnnouncementListResponse(BaseModel):
    items: list[AnnouncementItem]


# ---- 考勤 ----


class AttendanceRow(BaseModel):
    id: int
    member_name: str
    course_type: str
    coach_name: str
    boat_type: str
    boat_label: str
    status: str
    status_text: str
    checker_name: str
    created_at: str | None
    allowed_actions: list[str]


class AttendanceSlot(BaseModel):
    slot_id: int
    start_text: str
    end_text: str
    count: int
    rows: list[AttendanceRow]


class AttendanceDay(BaseModel):
    date: str
    weekday_text: str
    count: int
    slots: list[AttendanceSlot]


class AttendanceCounts(BaseModel):
    attended: int
    absent: int
    adjusted: int
    booked: int
    cancelled: int


class AttendanceResponse(BaseModel):
    start: str
    end: str
    counts: AttendanceCounts
    days: list[AttendanceDay]


# ---- 约课策略 ----


class PolicyItem(BaseModel):
    scope: str
    min_lead_hours: int
    cancel_deadline_hours: int
    max_horizon_days: int
    allow_proxy: bool
    allow_guest: bool
    remind_hours_before: int


class PolicyListResponse(BaseModel):
    items: list[PolicyItem]

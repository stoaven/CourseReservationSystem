"""PC 管理后台页面（服务端渲染）。

表单提交走 POST + RedirectResponse（PRG），不依赖前端 JS。
"""

import datetime as dt
import functools
from pathlib import Path
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import AppError
from app.models import (
    ROLE_COACH,
    Announcement,
    Boat,
    BoatType,
    BoatUnavailability,
    Booking,
    ClubHours,
    ClubHoursException,
    CoachSlotState,
    Member,
    SlotBoatUsage,
    TimeSlot,
)
from app.security.auth import ADMIN_COOKIE, current_staff_page, issue_token
from app.security.password import verify_password
from app.services import booking as booking_service
from app.services import members as member_service
from app.services import messages as message_service
from app.services import scheduling as scheduling_service

router = APIRouter(prefix="/admin", tags=["管理后台"])


class _Anon:
    """登录页用的占位身份。"""

    id = 0
    name = "未登录"


_ANON = _Anon()
templates = Jinja2Templates(directory=str(Path(__file__).parent.parent / "templates"))

WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def _render(request: Request, name: str, context: dict, staff: Member, status=200):
    context.setdefault("staff", staff)
    context.setdefault("nav", _NAV)
    context.setdefault("today", dt.date.today())
    context.setdefault("weekdays", WEEKDAYS)
    resp = templates.TemplateResponse(
        request, name, context, status_code=status
    )
    # 后台页面迭代频繁，禁止 HTML 缓存，避免手机端拿到旧页面（样式已用 ?v= 版本号管理）
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _form_error_page(render_page):
    """表单处理器的装饰器：服务层抛 AppError 时回滚，并重新渲染来源页、带上错误条。

    浏览器直接提交表单时，原本会落到一页 JSON；现在停留在同一页看到红条提示。
    沿用原来的状态码（400 / 404 / 409），接口语义不变。
    render_page(request, db, staff, exc, form)：form 是这次提交的表单字段。
    """

    def decorate(handler):
        @functools.wraps(handler)
        def wrapper(*args, **kwargs):
            try:
                return handler(*args, **kwargs)
            except AppError as exc:
                kwargs["db"].rollback()
                return render_page(
                    kwargs["request"], kwargs["db"], kwargs["staff"], exc, kwargs
                )

        return wrapper

    return decorate


# (href, label, desktop_only)：运营管理类页面对移动端隐藏
_NAV = [
    ("/admin", "首页", False),
    ("/admin/boats", "艇型与艇台账", False),
    ("/admin/members", "成员管理", False),
    ("/admin/hours", "可预约时间范围", True),
    ("/admin/coaches", "教练与档期", True),
    ("/admin/announcements", "公告", False),
    ("/admin/attendance", "考勤报表", True),
]


# --------------------------------------------------------------------------
@router.get("")
def index(
    request: Request,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    today = dt.date.today()
    slots = scheduling_service.list_slots(db, today)
    boat_count = db.scalar(select(func.count(Boat.id))) or 0
    unread = message_service.unread_count(db, staff.id)
    # 今日约课明细：按可预约时段分块，块内按艇号分块（座位级拼艇视图）
    today_groups = []
    for s in slots:
        bookings = db.scalars(
            select(Booking)
            .where(Booking.time_slot_id == s.id)
            .order_by(Booking.boat_id, Booking.seat_no, Booking.id)
        ).all()
        rows = []
        boat_groups = []
        bg = None
        active_count = 0
        for b in bookings:
            if b.status != booking_service.STATUS_CANCELLED:
                active_count += 1
            bt = db.get(BoatType, b.boat_type_id)
            boat = db.get(Boat, b.boat_id) if b.boat_id else None
            row = {
                "member_name": b.actual_name,
                "course_type": "私教课" if b.coach_id else "自由训练",
                "boat_type": bt.name if bt else "",
                "boat_code": boat.code if boat else "",
                "seat_no": b.seat_no,
                "status_text": booking_service._status_text(b.status),
                "create_time": (
                    b.created_at.strftime("%Y-%m-%d %H:%M:%S")
                    if b.created_at else ""
                ),
            }
            rows.append(row)
            if boat is None:
                continue
            if bg is None or bg["boat_code"] != boat.code:
                bg = {"boat_code": boat.code, "rows": []}
                boat_groups.append(bg)
            bg["rows"].append(row)
        if rows:
            # 已取消的预约默认不显示，所以人次与总数都只数没取消的，数字才和可见行对得上
            today_groups.append(
                {
                    "slot": s,
                    "rows": rows,
                    "boat_groups": boat_groups,
                    "active_count": active_count,
                    "cancelled_count": len(rows) - active_count,
                }
            )
    return _render(
        request,
        "admin/index.html",
        {
            "slots": slots,
            "booking_count": sum(g["active_count"] for g in today_groups),
            "boat_count": boat_count,
            "unread": unread,
            "member_count": db.scalar(select(func.count(Member.id))) or 0,
            "today_groups": today_groups,
        },
        staff,
    )


# --------------------------------------------------------------------------
def _boats_context(db: Session) -> dict:
    types = db.scalars(select(BoatType).order_by(BoatType.display_order)).all()
    type_name = {t.id: t.code for t in types}
    boats = db.scalars(select(Boat).order_by(Boat.code)).all()
    rows = [
        {
            "boat": b,
            "type_code": type_name.get(b.boat_type_id, str(b.boat_type_id)),
        }
        for b in boats
    ]
    # 「设为不可用」下拉的分组：按艇型的显示顺序（与库存列表一致），只列在役的艇
    in_service = [b for b in boats if b.status == "in_service"]
    options = [
        {"code": t.code, "boats": [b for b in in_service if b.boat_type_id == t.id]}
        for t in types
    ]
    return {
        "types": types,
        "rows": rows,
        "boat_options": [g for g in options if g["boats"]],
        "unavailable": _unavailable_rows(db, type_name),
    }


def _unavailable_rows(db: Session, type_name: dict) -> list[dict]:
    """当日不可用的艇：只列今天及以后的记录，并数出当天约在这条艇上的预约（它们不会被自动取消）。"""
    today = dt.date.today()
    records = db.execute(
        select(BoatUnavailability, Boat)
        .join(Boat, Boat.id == BoatUnavailability.boat_id)
        .where(BoatUnavailability.date >= today)
        .order_by(BoatUnavailability.date, Boat.code)
    ).all()
    if not records:
        return []
    # (艇, 日期) → 当天约在这条艇上的有效预约数
    booked = {
        (boat_id, day): count
        for boat_id, day, count in db.execute(
            select(Booking.boat_id, TimeSlot.date, func.count(Booking.id))
            .join(TimeSlot, TimeSlot.id == Booking.time_slot_id)
            .where(
                TimeSlot.date >= today,
                Booking.status != booking_service.STATUS_CANCELLED,
            )
            .group_by(Booking.boat_id, TimeSlot.date)
        ).all()
    }
    return [
        {
            "record": record,
            "boat": boat,
            "type_code": type_name.get(boat.boat_type_id, ""),
            "bookings": booked.get((boat.id, record.date), 0),
        }
        for record, boat in records
    ]


def _boats_page(
    request: Request, db: Session, staff: Member, error=None, status=200
):
    """「艇型与艇台账」页。error 非空时在页首显示错误条（表单出错后重新渲染用）。"""
    return _render(
        request,
        "admin/boats.html",
        {
            **_boats_context(db),
            "today": dt.date.today().isoformat(),
            "error": error,
        },
        staff,
        status=status,
    )


def _boats_form_error(request, db, staff, exc, form):
    return _boats_page(request, db, staff, error=str(exc), status=exc.http_status)


@router.get("/boats")
def boats(
    request: Request,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    return _boats_page(request, db, staff)


@router.post("/boats/create")
def boat_create(
    request: Request,
    code: str = Form(...),
    boat_type_id: int = Form(...),
    note: str = Form(""),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    """新增艇台账。"""
    try:
        scheduling_service.create_boat(db, code, boat_type_id, note or None)
        db.commit()
    except AppError as e:
        db.rollback()
        return _boats_page(request, db, staff, error=str(e), status=400)
    return RedirectResponse("/admin/boats", status_code=303)


@router.post("/boats/{boat_id}/edit")
def boat_edit(
    request: Request,
    boat_id: int,
    code: str = Form(...),
    boat_type_id: int = Form(...),
    note: str = Form(""),
    status: str = Form("in_service"),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    """编辑艇台账。"""
    try:
        scheduling_service.update_boat(
            db, boat_id, code, boat_type_id, note or None, status or None
        )
        db.commit()
    except AppError as e:
        db.rollback()
        return _boats_page(request, db, staff, error=str(e), status=400)
    return RedirectResponse("/admin/boats", status_code=303)


@router.post("/boats/{boat_id}/delete")
def boat_delete(
    request: Request,
    boat_id: int,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    """删除艇台账。"""
    try:
        scheduling_service.delete_boat(db, boat_id)
        db.commit()
    except AppError as e:
        db.rollback()
        return _boats_page(request, db, staff, error=str(e), status=400)
    return RedirectResponse("/admin/boats", status_code=303)


def _form_date(value: str) -> dt.date:
    """表单里的日期（YYYY-MM-DD）：格式不对时给 400 错误页，而不是 500。"""
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        raise AppError("日期格式不对，应为 YYYY-MM-DD") from None


def _mark_boat_unavailable(db: Session, boat_id: int, day: dt.date, reason: str) -> None:
    """登记某艇某日不可用（维修、损坏），并重算当天各时间片的艇型容量。"""
    if day < dt.date.today():
        # 列表只列今天及以后的记录：过去的日期登记了也看不见、没法从页面上恢复
        raise AppError("只能登记今天及以后的日期")
    if len(reason) > 64:  # reason 列的长度
        raise AppError("原因最多 64 个字")
    scheduling_service.set_boat_unavailable(db, boat_id, day, reason or None)
    scheduling_service.refresh_day_capacity(db, day)


@router.post("/boats/unavailable")
@_form_error_page(_boats_form_error)
def boat_mark_unavailable(
    request: Request,
    boat_id: int = Form(...),
    date: str = Form(...),
    reason: str = Form(""),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    """艇台账页「当日不可用的艇」的登记表单（艇在下拉里选）。"""
    _mark_boat_unavailable(db, boat_id, _form_date(date), reason.strip())
    db.commit()
    return RedirectResponse("/admin/boats#unavailable", status_code=303)


@router.post("/boats/{boat_id}/unavailable")
@_form_error_page(_boats_form_error)
def mark_unavailable(
    boat_id: int,
    request: Request,
    date: str = Form(...),
    reason: str = Form(""),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    """按艇登记当日不可用（与上面的表单等价，艇在路径里）。"""
    _mark_boat_unavailable(db, boat_id, _form_date(date), reason.strip())
    db.commit()
    return RedirectResponse("/admin/boats#unavailable", status_code=303)


@router.post("/boats/{boat_id}/available")
@_form_error_page(_boats_form_error)
def mark_available(
    boat_id: int,
    request: Request,
    date: str = Form(...),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    """恢复某艇某日可用，并重算当天各时间片的艇型容量。"""
    day = _form_date(date)
    scheduling_service.clear_boat_unavailable(db, boat_id, day)
    scheduling_service.refresh_day_capacity(db, day)
    db.commit()
    return RedirectResponse("/admin/boats#unavailable", status_code=303)


# --------------------------------------------------------------------------
def _member_page_context(db: Session, q: str = "") -> dict:
    """成员页数据。页面只下发脱敏值。

    完整手机号、证件号、紧急联系电话不进 HTML（编辑弹窗是按列表逐个渲染的，
    回填明文就等于把全表成员的证件号写进页面源码）。编辑弹窗打开时由前端经
    GET /api/admin/members/{id}（每次调用写审计）拉取明文回填。
    """
    stmt = select(Member)
    if q:
        stmt = stmt.where(Member.name.like(f"%{q}%") | Member.phone.like(f"%{q}%"))
    rows = db.scalars(stmt.order_by(Member.id)).all()
    items = []
    for m in rows:
        view = member_service.member_view(m, role="staff")
        for plaintext_key in ("id_number", "phone", "ec_phone"):
            view.pop(plaintext_key, None)
        bits = view["role_bits"] or 0
        view["role_tags"] = [
            label for value, label in ROLE_CHOICES if bits & int(value)
        ]
        # 编辑弹窗里每个权限复选框的勾选状态（Jinja 不做位运算）
        view["role_flags"] = [
            {
                "value": value,
                "label": label,
                "checked": bool(bits & int(value)),
            }
            for value, label in ROLE_CHOICES
        ]
        # 带教练/管理位却仍是默认密码：列表里标出来，保存时服务层会要求改掉
        view["default_password"] = bool(
            bits & member_service.STAFF_ROLE_BITS
        ) and member_service.uses_default_password(m)
        view["has_emergency_contact"] = bool(m.ec_name or m.ec_phone_enc)
        # 移动端信息弹窗：白名单字段（联系方式一律脱敏，明文查看走带审计的 reveal 接口）；
        # 下划线开头的键不显示，只给页面脚本用（_status 决定「禁用 / 启用」按钮）
        view["info"] = {
            "ID": view["id"],
            "_status": view["status"],
            "姓名": view["name"],
            "昵称": view["nickname"],
            "性别": view.get("gender_text") or "—",
            "手机号": view.get("phone_masked", "—"),
            "证件类型": {"id_card": "身份证", "passport": "护照"}.get(
                view.get("id_type"), view.get("id_type") or "—"
            ),
            "证件号": view.get("id_number_masked", "—"),
            "有效期": f'{view["membership_start"]} ~ {view["membership_end"]}',
            "权限": "、".join(view["role_tags"]) or "—",
            "状态": {"active": "正常", "disabled": "已禁用", "pending_bind": "待绑定"}.get(
                view["status"], view["status"]
            ),
            "紧急联系人": view.get("ec_name") or "—",
            "紧急联系人关系": view.get("ec_relation") or "—",
            "紧急联系电话": view.get("ec_phone_masked") or "—",
            "安全须知": "已确认" if view.get("safety_confirmed") else "未确认",
        }
        items.append(view)
    # 新增弹窗与编辑弹窗共用一套字段宏；新增模式权限默认只勾会员
    create_flags = [
        {"value": value, "label": label, "checked": value == "1"}
        for value, label in ROLE_CHOICES
    ]
    return {"members": items, "q": q, "create_flags": create_flags}


def _member_page(request: Request, db: Session, staff: Member, q: str = "", error=None, status=200):
    """成员页。error 非空时在页首显示错误条（表单出错后重新渲染用）。"""
    return _render(
        request,
        "admin/members.html",
        {**_member_page_context(db, q), "error": error},
        staff,
        status=status,
    )


def _member_form_error(request, db, staff, exc, form):
    return _member_page(request, db, staff, error=str(exc), status=exc.http_status)


@router.get("/members")
def members(
    request: Request,
    q: str = "",
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    return _member_page(request, db, staff, q=q)


@router.post("/members")
@_form_error_page(_member_form_error)
def create_member(
    request: Request,
    name: str = Form(...),
    nickname: str = Form(""),
    gender: str = Form(""),
    roles: list[str] = Form([]),
    id_type: str = Form("id_card"),
    id_number: str = Form(...),
    phone: str = Form(...),
    ec_name: str = Form(""),
    ec_relation: str = Form(""),
    ec_phone: str = Form(""),
    password: str = Form(""),
    membership_start: str = Form(""),
    membership_end: str = Form(""),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    role_bits = _parse_roles(roles)
    member_service.create_member(
        db,
        name=name,
        nickname=nickname or None,  # 不填默认与姓名相同（服务层处理）
        gender=gender or None,
        id_type=id_type,
        id_number=id_number,
        phone=phone,
        ec_name=ec_name or None,
        ec_relation=ec_relation or None,
        ec_phone=ec_phone or None,
        password=password or None,  # 留空用默认密码；教练/管理位必填（服务层校验）
        membership_start=dt.date.fromisoformat(membership_start)
        if membership_start
        else None,
        membership_end=dt.date.fromisoformat(membership_end) if membership_end else None,
        role_bits=role_bits,
    )
    db.commit()
    return RedirectResponse("/admin/members", status_code=303)


ROLE_CHOICES = [("1", "会员"), ("2", "教练"), ("4", "管理"), ("8", "散客（预留）")]


def _parse_roles(roles: list[str]) -> int:
    """把权限多选框解析成位掩码；一个都不勾默认给会员位。"""
    bits = 0
    for r in roles:
        try:
            bits |= int(r)
        except ValueError:
            continue
    return bits or 1


@router.post("/members/{member_id}/status")
@_form_error_page(_member_form_error)
def set_member_status(
    member_id: int,
    request: Request,
    status: str = Form(...),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    """立即禁用 / 启用成员：禁用后无法预约课程，也无法登录小程序。"""
    if status not in ("active", "disabled"):
        raise AppError("未知的状态", code=40000, http_status=400)
    member = member_service.get_member(db, member_id)
    if member.status not in ("cancelled",):  # 已注销的不动
        member.status = status
    db.commit()
    return RedirectResponse("/admin/members", status_code=303)


@router.post("/members/{member_id}/membership")
def update_membership(
    member_id: int,
    membership_start: str = Form(...),
    membership_end: str = Form(...),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    member_service.set_membership(
        db,
        member_id,
        dt.date.fromisoformat(membership_start),
        dt.date.fromisoformat(membership_end),
    )
    db.commit()
    return RedirectResponse("/admin/members", status_code=303)


# --------------------------------------------------------------------------
@router.post("/members/{member_id}/password")
@_form_error_page(_member_form_error)
def set_member_password(
    member_id: int,
    request: Request,
    password: str = Form(...),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    """给某个账号设置登录密码（走服务层校验：教练/管理位不能设成默认密码）。"""
    member = member_service.get_member(db, member_id)
    member_service.admin_update_member(db, member, password=password)
    db.commit()
    return RedirectResponse("/admin/members", status_code=303)


@router.post("/members/{member_id}/edit")
@_form_error_page(_member_form_error)
def edit_member_save(
    member_id: int,
    request: Request,
    name: str = Form(""),
    phone: str = Form(""),
    id_type: str = Form(""),
    id_number: str = Form(""),
    nickname: str = Form(""),
    gender: str = Form(""),
    roles: list[str] = Form([]),
    password: str = Form(""),
    avatar_url: str = Form(""),
    ec_name: str = Form(""),
    ec_relation: str = Form(""),
    ec_phone: str = Form(""),
    clear_ec: str = Form(""),
    membership_start: str = Form(""),
    membership_end: str = Form(""),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    if clear_ec:
        # 清除紧急联系人要显式勾选：留空不再等于清除
        contact = {"ec_name": "", "ec_relation": "", "ec_phone": ""}
    else:
        # 完整紧急联系电话不在页面里（点开弹窗才拉取），留空表示不修改
        contact = {
            "ec_name": ec_name,
            "ec_relation": ec_relation,
            "ec_phone": ec_phone or None,
        }
    member = member_service.get_member(db, member_id)
    member_service.admin_update_member(
        db,
        member,
        name=name,
        phone=phone,
        id_type=id_type,
        id_number=id_number,
        nickname=nickname,
        gender=gender,
        role_bits=_parse_roles(roles),
        password=password or None,  # 留空不修改
        avatar_url=avatar_url,
        **contact,
    )
    if membership_start and membership_end:
        member_service.set_membership(
            db,
            member_id,
            dt.date.fromisoformat(membership_start),
            dt.date.fromisoformat(membership_end),
        )
    db.commit()
    return RedirectResponse("/admin/members", status_code=303)


def _hours_page(request: Request, db: Session, staff: Member, error=None, status=200):
    """「可预约时间范围」页。error 非空时在页首显示错误条（表单出错后重新渲染用）。"""
    windows = db.scalars(select(ClubHours).order_by(ClubHours.weekday, ClubHours.start_time)).all()
    weekly_windows = [w for w in windows if w.valid_from is None and w.valid_to is None]
    dated_windows = [w for w in windows if w not in weekly_windows]
    exceptions = db.scalars(
        select(ClubHoursException).order_by(ClubHoursException.date)
    ).all()
    # 未来 7 天已生成的时间片预览（按天分组）
    today = dt.date.today()
    upcoming = scheduling_service.list_slots_between(
        db, today, today + dt.timedelta(days=6)
    )
    slot_days = []
    for s in upcoming:
        s.active_bookings = db.scalar(
            select(func.count(Booking.id)).where(
                Booking.time_slot_id == s.id, Booking.status == "booked"
            )
        )
        if slot_days and slot_days[-1]["date"] == s.date:
            slot_days[-1]["slots"].append(s)
        else:
            slot_days.append({"date": s.date, "slots": [s]})
    return _render(
        request,
        "admin/hours.html",
        {
            "weekly_windows": weekly_windows,
            "dated_windows": dated_windows,
            "exceptions": exceptions,
            "slot_days": slot_days,
            "error": error,
        },
        staff,
        status=status,
    )


def _hours_form_error(request, db, staff, exc, form):
    return _hours_page(request, db, staff, error=str(exc), status=exc.http_status)


@router.get("/hours")
def hours(
    request: Request,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    return _hours_page(request, db, staff)


@router.post("/hours")
@_form_error_page(_hours_form_error)
def create_window(
    request: Request,
    weekday: int = Form(...),
    start_time: str = Form(...),
    end_time: str = Form(...),
    valid_from: str = Form(""),
    valid_to: str = Form(""),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    scheduling_service.set_club_hours(
        db,
        weekday,
        dt.time.fromisoformat(start_time),
        dt.time.fromisoformat(end_time),
        valid_from=dt.date.fromisoformat(valid_from) if valid_from else None,
        valid_to=dt.date.fromisoformat(valid_to) if valid_to else None,
    )
    db.commit()
    return RedirectResponse("/admin/hours", status_code=303)


@router.post("/hours/{window_id}/delete")
@_form_error_page(_hours_form_error)
def delete_window(
    request: Request,
    window_id: int,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    scheduling_service.delete_club_hours(db, window_id)
    db.commit()
    return RedirectResponse("/admin/hours", status_code=303)


@router.post("/hours/exceptions")
@_form_error_page(_hours_form_error)
def create_exception(
    request: Request,
    date: str = Form(...),
    mode: str = Form(...),
    start_time: str = Form(""),
    end_time: str = Form(""),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    scheduling_service.set_exception(
        db,
        dt.date.fromisoformat(date),
        mode,
        dt.time.fromisoformat(start_time) if start_time else None,
        dt.time.fromisoformat(end_time) if end_time else None,
    )
    db.commit()
    return RedirectResponse("/admin/hours", status_code=303)


@router.post("/hours/exceptions/{exception_id}/delete")
@_form_error_page(_hours_form_error)
def delete_exception(
    request: Request,
    exception_id: int,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    scheduling_service.delete_exception(db, exception_id)
    db.commit()
    return RedirectResponse("/admin/hours", status_code=303)


@router.post("/hours/generate")
@_form_error_page(_hours_form_error)
def generate_slots(
    request: Request,
    days: int = Form(scheduling_service.DEFAULT_HORIZON_DAYS),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    scheduling_service.generate_upcoming_slots(db, days)
    db.commit()
    return RedirectResponse("/admin/hours", status_code=303)


def _attendance_form_error(request, db, staff, exc, form):
    """考勤页的按钮出错：回到同一日期范围的考勤页并显示错误条。"""
    return _attendance_page(
        request,
        db,
        staff,
        start=form.get("start") or None,
        end=form.get("end") or None,
        error=str(exc),
        status=exc.http_status,
    )


@router.post("/attendance/{booking_id}/checkin")
@_form_error_page(_attendance_form_error)
def attendance_checkin(
    request: Request,
    booking_id: int,
    start: str = Form(""),
    end: str = Form(""),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    """后台代签到：标记到岗，记录点名的管理员；已标缺勤的可以改判为已到。"""
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise AppError("预约不存在", code=40000, http_status=400)
    if booking.status not in (
        booking_service.STATUS_BOOKED,
        booking_service.STATUS_ABSENT,
    ):
        raise AppError("该预约当前状态不可签到", code=40001, http_status=400)
    booking_service.record_attendance(
        db, booking, booking_service.STATUS_ATTENDED, by=staff
    )
    db.commit()
    return _attendance_redirect(start, end)


@router.post("/attendance/{booking_id}/absent")
@_form_error_page(_attendance_form_error)
def attendance_absent(
    request: Request,
    booking_id: int,
    start: str = Form(""),
    end: str = Form(""),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    """后台标记缺勤：记录操作人；已签到的可以改判为缺勤。"""
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise AppError("预约不存在", code=40000, http_status=400)
    if booking.status not in (
        booking_service.STATUS_BOOKED,
        booking_service.STATUS_ATTENDED,
    ):
        raise AppError("该预约当前状态不可标记缺勤", code=40001, http_status=400)
    booking_service.record_attendance(
        db, booking, booking_service.STATUS_ABSENT, by=staff
    )
    db.commit()
    return _attendance_redirect(start, end)


@router.post("/attendance/{booking_id}/cancel")
@_form_error_page(_attendance_form_error)
def attendance_cancel(
    request: Request,
    booking_id: int,
    start: str = Form(""),
    end: str = Form(""),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    """后台取消预约：不受会员截止时长限制，释放艇位并通知会员。"""
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise AppError("预约不存在", code=40000, http_status=400)
    if booking.status != booking_service.STATUS_BOOKED:
        raise AppError("该预约当前状态不可取消", code=40001, http_status=400)
    booking_service.cancel_booking(
        db, booking, by_staff=staff, reason="后台取消"
    )
    db.commit()
    return _attendance_redirect(start, end)


def _attendance_redirect(start: str, end: str) -> RedirectResponse:
    if start and end:
        return RedirectResponse(
            f"/admin/attendance?start={start}&end={end}", status_code=303
        )
    return RedirectResponse("/admin/attendance", status_code=303)


@router.post("/hours/slots/{slot_id}/delete")
@_form_error_page(_hours_form_error)
def delete_time_slot(
    request: Request,
    slot_id: int,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    """删除单个时间片。有人预约的时段不可删（按钮也不会展示）。"""
    slot = db.get(TimeSlot, slot_id)
    if slot is None:
        raise AppError("时间片不存在", code=40000, http_status=400)
    active = db.scalar(
        select(func.count(Booking.id)).where(
            Booking.time_slot_id == slot_id, Booking.status == "booked"
        )
    )
    if active:
        raise AppError(
            f"该时段有 {active} 条预约，请先在考勤或约课列表中取消",
            code=40001,
            http_status=400,
        )
    db.query(SlotBoatUsage).filter(SlotBoatUsage.time_slot_id == slot_id).delete()
    db.query(CoachSlotState).filter(CoachSlotState.time_slot_id == slot_id).delete()
    db.delete(slot)
    db.commit()
    return RedirectResponse("/admin/hours", status_code=303)


# --------------------------------------------------------------------------
def _coaches_page(
    request: Request,
    db: Session,
    staff: Member,
    start: str | None = None,
    end: str | None = None,
    date: str | None = None,  # 兼容单日旧链接
    error=None,
    status=200,
):
    """「教练与档期」页。error 非空时在页首显示错误条（表单出错后重新渲染用）。"""
    today = dt.date.today()
    if start or end:
        day_start = dt.date.fromisoformat(start) if start else today
        day_end = dt.date.fromisoformat(end) if end else day_start
    else:
        day_start = day_end = dt.date.fromisoformat(date) if date else today
    if day_end < day_start:
        day_start, day_end = day_end, day_start

    slots = scheduling_service.list_slots_between(db, day_start, day_end)
    rows = db.scalars(
        select(Member)
        .where(Member.role_bits.bitwise_and(ROLE_COACH) != 0)
        .order_by(Member.id)
    ).all()
    # 时间片按天分组：一天一张矩阵表
    day_groups = []
    for s in slots:
        if day_groups and day_groups[-1]["date"] == s.date:
            day_groups[-1]["slots"].append(s)
        else:
            day_groups.append({"date": s.date, "slots": [s]})
    items = []
    for c in rows:
        items.append(
            {
                "member": c,
                "state_map": {
                    s.id: scheduling_service.coach_state(db, c.id, s.id)
                    for s in slots
                },
            }
        )
    return _render(
        request,
        "admin/coaches.html",
        {
            "items": items,
            "day_groups": day_groups,
            "start": day_start.isoformat(),
            "end": day_end.isoformat(),
            "date": day_start.isoformat(),  # 兼容模板旧引用
            "error": error,
        },
        staff,
        status=status,
    )


def _coaches_form_error(request, db, staff, exc, form):
    """档期页的操作出错：回到同一日期范围的档期页并显示错误条。"""
    return _coaches_page(
        request,
        db,
        staff,
        start=form.get("start") or None,
        end=form.get("end") or None,
        date=form.get("date"),
        error=str(exc),
        status=exc.http_status,
    )


@router.get("/coaches")
def coaches(
    request: Request,
    start: str | None = None,
    end: str | None = None,
    date: str | None = None,  # 兼容单日旧链接
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    return _coaches_page(request, db, staff, start=start, end=end, date=date)


def _coaches_redirect(date_str: str, start: str, end: str) -> RedirectResponse:
    """改完状态跳回原视图：范围查询保留范围，单日查询保留单日。"""
    if start and end:
        return RedirectResponse(
            f"/admin/coaches?start={start}&end={end}", status_code=303
        )
    return RedirectResponse(f"/admin/coaches?date={date_str}", status_code=303)


@router.post("/coaches/{coach_id}/slots/{slot_id}/state")
@_form_error_page(_coaches_form_error)
def set_coach_slot_state(
    request: Request,
    coach_id: int,
    slot_id: int,
    state: str = Form(...),
    date: str = Form(...),
    start: str = Form(""),
    end: str = Form(""),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    """设置教练在单个时间片的状态（可接客 / 在场不接客 / 不在场）。

    设为不在场时级联取消该时段的私教预约并邀请改约。
    """
    if state not in ("available", "present_only", "absent"):
        raise AppError("未知的状态", code=40000, http_status=400)
    scheduling_service.admin_set_coach_state(db, coach_id, slot_id, state)
    db.commit()
    return _coaches_redirect(date, start, end)


@router.post("/coaches/{coach_id}/presence")
@_form_error_page(_coaches_form_error)
def set_presence(
    request: Request,
    coach_id: int,
    date: str = Form(...),
    present: str = Form("1"),
    start: str = Form(""),
    end: str = Form(""),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    scheduling_service.bulk_set_presence(
        db, dt.date.fromisoformat(date), [coach_id], present == "1"
    )
    db.commit()
    return _coaches_redirect(date, start, end)


# --------------------------------------------------------------------------
def _announcements_page(request: Request, db: Session, staff: Member, error=None, status=200):
    """公告列表页。error 非空时在页首显示错误条（表单出错后重新渲染用）。"""
    rows = db.scalars(
        # MySQL 不支持 NULLS LAST，用两段排序表达同样的意思
        select(Announcement).order_by(
            Announcement.published_at.is_(None), Announcement.published_at.desc()
        )
    ).all()
    items = []
    for a in rows:
        total = db.scalar(
            select(func.count(Member.id)).where(Member.status == "active")
        ) or 0
        items.append({"announcement": a, "read_total": total})
    return _render(
        request,
        "admin/announcements.html",
        {"items": items, "error": error},
        staff,
        status=status,
    )


def _announcements_form_error(request, db, staff, exc, form):
    return _announcements_page(request, db, staff, error=str(exc), status=exc.http_status)


@router.get("/announcements")
def announcements(
    request: Request,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    return _announcements_page(request, db, staff)


@router.get("/announcements/{ann_id}/edit")
def edit_announcement_form(
    ann_id: int,
    request: Request,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    """公告编辑页。"""
    ann = message_service.get_announcement(db, ann_id)
    return _render(
        request,
        "admin/announcement_edit.html",
        {"a": ann},
        staff,
    )


@router.post("/announcements/{ann_id}/edit")
@_form_error_page(_announcements_form_error)
def edit_announcement_save(
    request: Request,
    ann_id: int,
    title: str = Form(...),
    body: str = Form(...),
    scope_type: str = Form("all"),
    pinned: str = Form(""),
    strong_alert: str = Form(""),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    ann = message_service.get_announcement(db, ann_id)
    message_service.update_announcement(
        db,
        ann,
        title=title,
        body=body,
        scope_type=scope_type,
        pinned=bool(pinned),
        strong_alert=bool(strong_alert),
    )
    db.commit()
    return RedirectResponse("/admin/announcements", status_code=303)


@router.post("/announcements/{ann_id}/delete")
@_form_error_page(_announcements_form_error)
def delete_announcement(
    request: Request,
    ann_id: int,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    message_service.delete_announcement(db, ann_id)
    db.commit()
    return RedirectResponse("/admin/announcements", status_code=303)


@router.post("/announcements")
@_form_error_page(_announcements_form_error)
def create_announcement(
    request: Request,
    title: str = Form(...),
    body: str = Form(...),
    scope_type: str = Form("all"),
    pinned: str = Form(""),
    strong_alert: str = Form(""),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    message_service.publish_announcement(
        db,
        title=title,
        body=body,
        publisher_id=staff.id,
        scope_type=scope_type,
        pinned=bool(pinned),
        strong_alert=bool(strong_alert),
    )
    db.commit()
    return RedirectResponse("/admin/announcements", status_code=303)


# --------------------------------------------------------------------------
def _attendance_page(
    request: Request,
    db: Session,
    staff: Member,
    start: str | None = None,
    end: str | None = None,
    date: str | None = None,  # 兼容旧链接的单日查询
    error=None,
    status=200,
):
    """「考勤报表」页。error 非空时在页首显示错误条（表单出错后重新渲染用）。"""
    today = dt.date.today()
    if start or end:
        day_start = dt.date.fromisoformat(start) if start else today
        day_end = dt.date.fromisoformat(end) if end else day_start
    else:
        day_start = day_end = dt.date.fromisoformat(date) if date else today
    if day_end < day_start:
        day_start, day_end = day_end, day_start

    slots = scheduling_service.list_slots_between(db, day_start, day_end)
    rows = []
    days = []  # 按天分组：[{date, rows}]
    cancelled_count = 0  # 已取消不进列表，仅在顶部统计中保留数量
    for slot in slots:
        bookings = db.scalars(
            select(Booking).where(Booking.time_slot_id == slot.id).order_by(Booking.id)
        ).all()
        for b in bookings:
            if b.status == "cancelled":
                cancelled_count += 1
                continue
            checker = db.get(Member, b.checked_in_by) if b.checked_in_by else None
            bt = db.get(BoatType, b.boat_type_id)
            coach = db.get(Member, b.coach_id) if b.coach_id else None
            _boat = db.get(Boat, b.boat_id) if b.boat_id else None
            boat_label = (
                f"{_boat.code} · #{b.seat_no}"
                if _boat is not None and b.seat_no
                else (_boat.code if _boat is not None else "")
            )
            row = {
                "booking": b,
                "slot": slot,
                "member_name": b.actual_name,
                "course_type": "私教课" if b.coach_id else "自由训练",
                "coach_name": coach.name if coach else "",
                "boat_type": bt.name if bt else "",
                "boat_label": boat_label,
                "status_text": booking_service._status_text(b.status),
                "checker_name": checker.name if checker else "",
                "create_time": (
                    b.created_at.strftime("%Y-%m-%d %H:%M:%S")
                    if b.created_at else ""
                ),
                "slot_text": (
                    slot.start_time.strftime("%H:%M")
                    + " - "
                    + slot.end_time.strftime("%H:%M")
                ),
            }
            rows.append(row)
            if days and days[-1]["date"] == slot.date:
                days[-1]["rows"].append(row)
            else:
                days.append({"date": slot.date, "rows": [row]})
    counts = {
        "attended": 0,
        "absent": 0,
        "adjusted": 0,
        "booked": 0,
        "cancelled": cancelled_count,
    }
    for r in rows:
        counts[r["booking"].status] = counts.get(r["booking"].status, 0) + 1
    return _render(
        request,
        "admin/attendance.html",
        {
            "rows": rows,
            "days": days,
            "counts": counts,
            "start": day_start.isoformat(),
            "end": day_end.isoformat(),
            "date": day_start.isoformat(),  # 兼容模板旧引用
            "error": error,
        },
        staff,
        status=status,
    )


@router.get("/attendance")
def attendance(
    request: Request,
    start: str | None = None,
    end: str | None = None,
    date: str | None = None,  # 兼容旧链接的单日查询
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_page),
):
    return _attendance_page(request, db, staff, start=start, end=end, date=date)


# --------------------------------------------------------------------------
# 登录
# --------------------------------------------------------------------------
_FORBIDDEN_TEXT = (
    "当前账号没有管理后台权限：账号可能已被禁用，或被取消了管理权限。请换一个管理账号登录。"
)


def _login_target(next_url: str) -> str:
    """登录后要跳回的后台页面。

    只接受站内的后台路径：这个值会进 Location，不能被当成跳向外站的入口。
    """
    parts = urlsplit(next_url or "")
    if parts.scheme or parts.netloc:
        return "/admin"
    if parts.path.rstrip("/") in ("/admin/login", "/admin/logout"):
        return "/admin"
    if parts.path != "/admin" and not parts.path.startswith("/admin/"):
        return "/admin"
    return parts.path + (f"?{parts.query}" if parts.query else "")


def admin_auth_error(request: Request, exc: AppError):
    """后台页面鉴权失败时给浏览器一个页面，而不是一页 JSON（接口仍返回 JSON）。

    未登录 / 登录过期：跳登录页，并带上原本要打开的地址，登录后回到那里。
    没有管理权限：在登录页上说明原因，可以当场换账号登录。
    """
    if exc.http_status == 401:
        login = "/admin/login"
        if request.method in ("GET", "HEAD"):
            here = request.url.path
            if request.url.query:
                here += f"?{request.url.query}"
            if here != "/admin":
                login += "?next=" + quote(_login_target(here), safe="")
        return RedirectResponse(login, status_code=303)
    return _render(
        request, "admin/login.html", {"error": _FORBIDDEN_TEXT, "next": ""}, _ANON, status=403
    )


@router.get("/login")
def login_form(request: Request, next: str = "", db: Session = Depends(get_db)):
    """后台登录页。next 是登录后要跳回的后台页面。"""
    return _render(
        request, "admin/login.html", {"error": None, "next": _login_target(next)}, _ANON
    )


@router.post("/login")
def login_submit(
    request: Request,
    phone: str = Form(...),
    password: str = Form(...),
    next: str = Form(""),
    db: Session = Depends(get_db),
):
    """手机号 + 密码登录，成功后把令牌写进 HttpOnly Cookie。

    管理员/教练用密码登录后台即视为账号启用：pending_bind 自动转 active
    （微信绑定是小程序侧的事，不阻塞 PC 后台使用）。已禁用、已注销的账号不发令牌。
    """
    target = _login_target(next)
    member = db.scalars(select(Member).where(Member.phone == phone)).first()
    if (
        member is None
        or not member.is_admin
        or not verify_password(password, member.password_hash)
    ):
        return _render(
            request,
            "admin/login.html",
            {
                "error": "手机号或密码不正确，或该账号没有管理权限",
                "next": target,
            },
            _ANON,
            status=401,
        )
    if member.status != "active":
        if member.status != "pending_bind":
            return _render(
                request,
                "admin/login.html",
                {"error": "该账号已被禁用，无法登录管理后台", "next": target},
                _ANON,
                status=401,
            )
        member.status = "active"
        db.commit()
    token = issue_token(member)
    response = RedirectResponse(target, status_code=303)
    response.set_cookie(
        ADMIN_COOKIE,
        token,
        httponly=True,
        samesite="lax",
        max_age=30 * 24 * 3600,
    )
    return response


@router.get("/logout")
def logout():
    response = RedirectResponse("/admin/login", status_code=303)
    response.delete_cookie(ADMIN_COOKIE)
    return response

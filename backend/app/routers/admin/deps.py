"""管理端接口共用的身份依赖与参数解析。"""

import datetime as dt

from app.errors import AppError
from app.security.auth import current_staff_api

__all__ = ["current_staff_api", "parse_date", "parse_int_range"]


def parse_date(value: str | None, name: str = "日期") -> dt.date | None:
    """`YYYY-MM-DD`；格式不对返回 400 而不是 500。"""
    if value is None or value == "":
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        raise AppError(f"{name}格式不对，应为 YYYY-MM-DD") from None


def parse_int_range(value, lo: int, hi: int, name: str = "取值") -> int | None:
    """闭区间内的整数；非数字或越界返回 400 并说明范围。"""
    if value is None or value == "":
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise AppError(f"{name}须为 {lo} 到 {hi} 的整数") from None
    if number < lo or number > hi:
        raise AppError(f"{name}须为 {lo} 到 {hi} 的整数")
    return number

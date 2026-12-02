"""ORM 基类与通用混入。"""

from datetime import datetime

from sqlalchemy import DateTime, func
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# MySQL 的 DATETIME 默认秒精度且四舍五入：刚写入的 now() 可能被存成比
# 查询时刻还晚 0.5 秒，导致「发布时间 <= now」这类过滤把刚发布的记录排除掉。
# 这里统一用 DATETIME(6) 保留微秒；其它方言仍用普通 DateTime。
DateTime6 = DateTime().with_variant(MySQLDateTime(fsp=6), "mysql")


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime6, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime6, server_default=func.now(), onupdate=func.now(), nullable=False
    )

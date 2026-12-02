"""role bits replace is_coach, add nickname avatar

权限改为位掩码（会员=1 教练=2 管理=4 散客=8）：
  管理员(id=1)        -> 4（纯管理）
  其余 is_coach 成员  -> 6（教练+管理）
  普通会员            -> 1
同时加 nickname（默认=name）与 avatar_url，删除 is_coach 列。

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-03
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f6a7b8c9d0e1"
down_revision: Union[str, None] = "e5f6a7b8c9d0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "member",
        sa.Column("role_bits", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column("member", sa.Column("nickname", sa.String(length=64), nullable=True))
    op.add_column(
        "member", sa.Column("avatar_url", sa.String(length=512), nullable=True)
    )
    # 数据迁移：按用户确认的映射
    op.execute("UPDATE member SET role_bits = 6 WHERE is_coach = 1 AND id <> 1")
    op.execute("UPDATE member SET role_bits = 4 WHERE is_coach = 1 AND id = 1")
    op.execute("UPDATE member SET nickname = name")
    op.drop_column("member", "is_coach")


def downgrade() -> None:
    op.add_column(
        "member",
        sa.Column(
            "is_coach", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.execute("UPDATE member SET is_coach = 1 WHERE (role_bits & 6) <> 0")
    op.drop_column("member", "avatar_url")
    op.drop_column("member", "nickname")
    op.drop_column("member", "role_bits")

"""add staff password

给会员表加 password_hash：仅教练/运营账号用它登录管理后台，
普通会员走微信登录，不用密码。

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-02
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "member", sa.Column("password_hash", sa.String(length=255), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("member", "password_hash")

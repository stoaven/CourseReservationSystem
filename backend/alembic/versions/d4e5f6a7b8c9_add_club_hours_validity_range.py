"""add club hours validity range

窗口加生效日期范围 valid_from / valid_to（可空 = 长期有效），
用于配置"冬季课表"这类带日期边界的排期。

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-02
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, None] = "c3d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("club_hours", sa.Column("valid_from", sa.Date(), nullable=True))
    op.add_column("club_hours", sa.Column("valid_to", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("club_hours", "valid_to")
    op.drop_column("club_hours", "valid_from")

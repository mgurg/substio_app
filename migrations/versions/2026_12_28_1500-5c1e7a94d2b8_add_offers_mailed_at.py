"""add offers.mailed_at

Revision ID: 5c1e7a94d2b8
Revises: 73a219a8e6b8
Create Date: 2026-12-28 15:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5c1e7a94d2b8"
down_revision: Union[str, Sequence[str], None] = "73a219a8e6b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("offers", sa.Column("mailed_at", sa.TIMESTAMP(timezone=True), nullable=True))
    op.create_index("ix_offers_mailed_at", "offers", ["mailed_at"])


def downgrade() -> None:
    op.drop_index("ix_offers_mailed_at", table_name="offers")
    op.drop_column("offers", "mailed_at")

"""add deleted_at to conversations

Revision ID: ad0b517c6238
Revises: 86350f06405c
Create Date: 2026-06-07 18:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'ad0b517c6238'
down_revision: Union[str, Sequence[str], None] = '86350f06405c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('conversations', sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('conversations', 'deleted_at')

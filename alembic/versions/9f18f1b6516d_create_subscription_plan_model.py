"""Create subscription plan model

Revision ID: 9f18f1b6516d
Revises: 95ac9988db6a
Create Date: 2025-02-15 15:48:14.560046

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9f18f1b6516d'
down_revision: Union[str, None] = '95ac9988db6a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass

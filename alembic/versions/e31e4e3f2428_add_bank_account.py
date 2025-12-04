"""add bank account

Revision ID: e31e4e3f2428
Revises: 9e9e0219de86
Create Date: 2025-02-05 13:14:04.485390

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e31e4e3f2428'
down_revision: Union[str, None] = '9e9e0219de86'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'doctor_bank_accounts',
        sa.Column('id', sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
        sa.Column('doctor_id', sa.dialects.postgresql.UUID(as_uuid=True), nullable=False, unique=True),
        sa.Column('customer_name', sa.String, nullable=True),
        sa.Column('account_number', sa.String, nullable=True),
        sa.Column('bank_name', sa.String, nullable=True),
        sa.Column('branch_name', sa.String, nullable=True),
        sa.Column('ifsc_code', sa.String, nullable=True),
        sa.Column('created_at', sa.DateTime, default=datetime.utcnow),
        sa.Column('updated_at', sa.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow),
        sa.ForeignKeyConstraint(['doctor_id'], ['doctor_profiles.id']),
        sa.UniqueConstraint('doctor_id', name='_doctor_bank_account_uc'),
    )

def downgrade() -> None:
    op.drop_table('doctor_bank_accounts')


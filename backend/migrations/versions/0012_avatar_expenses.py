"""аватар користувача та витрати в записах бортжурналу

Revision ID: 0012
Revises: 0011

users.avatar; car_entries: cost, currency, mileage, category, spent_at.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0012'
down_revision: Union[str, Sequence[str], None] = '0011'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('users') as batch:
        batch.add_column(sa.Column('avatar', sa.Text(), nullable=False, server_default=''))
    with op.batch_alter_table('car_entries') as batch:
        batch.add_column(sa.Column('cost', sa.Numeric(12, 2), nullable=True))
        batch.add_column(sa.Column('currency', sa.String(3), nullable=False, server_default='UAH'))
        batch.add_column(sa.Column('mileage', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('category', sa.String(20), nullable=False, server_default=''))
        batch.add_column(sa.Column('spent_at', sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column('expense_only', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table('car_entries') as batch:
        batch.drop_column('expense_only')
        batch.drop_column('spent_at')
        batch.drop_column('category')
        batch.drop_column('mileage')
        batch.drop_column('currency')
        batch.drop_column('cost')
    with op.batch_alter_table('users') as batch:
        batch.drop_column('avatar')

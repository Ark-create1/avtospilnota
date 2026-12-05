"""приватні авто й підписки на авторів

Revision ID: 0010
Revises: 0009

cars.is_private (приватне авто бачить лише власник), таблиця author_follows.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0010'
down_revision: Union[str, Sequence[str], None] = '0009'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('cars') as batch:
        batch.add_column(sa.Column('is_private', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        'author_follows',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('follower_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('author_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=True),
        sa.UniqueConstraint('follower_id', 'author_id', name='uq_author_follow'),
    )
    op.create_index('ix_author_follows_follower_id', 'author_follows', ['follower_id'])
    op.create_index('ix_author_follows_author_id', 'author_follows', ['author_id'])


def downgrade() -> None:
    op.drop_index('ix_author_follows_author_id', table_name='author_follows')
    op.drop_index('ix_author_follows_follower_id', table_name='author_follows')
    op.drop_table('author_follows')
    with op.batch_alter_table('cars') as batch:
        batch.drop_column('is_private')

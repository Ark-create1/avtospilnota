"""блокування користувачів і скарги

Revision ID: 0011
Revises: 0010
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0011'
down_revision: Union[str, Sequence[str], None] = '0010'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'user_blocks',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('blocker_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('blocked_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=True),
        sa.UniqueConstraint('blocker_id', 'blocked_id', name='uq_user_block'),
    )
    op.create_index('ix_user_blocks_blocker_id', 'user_blocks', ['blocker_id'])
    op.create_index('ix_user_blocks_blocked_id', 'user_blocks', ['blocked_id'])
    op.create_table(
        'reports',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('reporter_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(20), nullable=False),
        sa.Column('item_id', sa.Integer(), nullable=False),
        sa.Column('reason', sa.String(20), nullable=False),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('status', sa.String(12), nullable=False, server_default='open'),
        sa.Column('author_id', sa.Integer(), nullable=True),
        sa.Column('author_name', sa.String(60), nullable=True),
        sa.Column('snippet', sa.String(300), nullable=True),
        sa.Column('link', sa.String(160), nullable=True),
        sa.Column('created_at', sa.BigInteger(), nullable=True),
        sa.Column('resolved_by', sa.String(60), nullable=True),
        sa.Column('resolved_at', sa.BigInteger(), nullable=True),
    )
    op.create_index('ix_reports_reporter_id', 'reports', ['reporter_id'])
    op.create_index('ix_reports_status', 'reports', ['status'])


def downgrade() -> None:
    op.drop_index('ix_reports_status', table_name='reports')
    op.drop_index('ix_reports_reporter_id', table_name='reports')
    op.drop_table('reports')
    op.drop_index('ix_user_blocks_blocked_id', table_name='user_blocks')
    op.drop_index('ix_user_blocks_blocker_id', table_name='user_blocks')
    op.drop_table('user_blocks')

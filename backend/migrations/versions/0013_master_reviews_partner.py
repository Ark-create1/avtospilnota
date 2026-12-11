"""відгуки на СТО, лайки відгуків і партнерські СТО

Revision ID: 0013
Revises: 0012
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0013'
down_revision: Union[str, Sequence[str], None] = '0012'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('masters') as batch:
        batch.add_column(sa.Column('tier', sa.String(10), nullable=False, server_default='free'))
        batch.add_column(sa.Column('owner_id', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('details', sa.JSON(), nullable=True))
        batch.create_foreign_key('fk_masters_owner_id', 'users', ['owner_id'], ['id'], ondelete='SET NULL')
    op.create_table(
        'master_reviews',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('master_id', sa.Integer(), sa.ForeignKey('masters.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('rating', sa.Integer(), nullable=False),
        sa.Column('text', sa.Text(), nullable=True),
        sa.Column('created_at', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.BigInteger(), nullable=True),
        sa.Column('reply', sa.Text(), nullable=True),
        sa.Column('reply_at', sa.BigInteger(), nullable=True),
        sa.UniqueConstraint('master_id', 'user_id', name='uq_master_review'),
    )
    op.create_index('ix_master_reviews_master_id', 'master_reviews', ['master_id'])
    op.create_index('ix_master_reviews_user_id', 'master_reviews', ['user_id'])
    op.create_table(
        'master_review_likes',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('review_id', sa.Integer(), sa.ForeignKey('master_reviews.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=True),
        sa.UniqueConstraint('review_id', 'user_id', name='uq_review_like'),
    )
    op.create_index('ix_master_review_likes_review_id', 'master_review_likes', ['review_id'])
    op.create_index('ix_master_review_likes_user_id', 'master_review_likes', ['user_id'])


def downgrade() -> None:
    op.drop_index('ix_master_review_likes_user_id', table_name='master_review_likes')
    op.drop_index('ix_master_review_likes_review_id', table_name='master_review_likes')
    op.drop_table('master_review_likes')
    op.drop_index('ix_master_reviews_user_id', table_name='master_reviews')
    op.drop_index('ix_master_reviews_master_id', table_name='master_reviews')
    op.drop_table('master_reviews')
    with op.batch_alter_table('masters') as batch:
        batch.drop_constraint('fk_masters_owner_id', type_='foreignkey')
        batch.drop_column('details')
        batch.drop_column('owner_id')
        batch.drop_column('tier')

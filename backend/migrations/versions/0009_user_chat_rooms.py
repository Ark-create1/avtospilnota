"""кімнати чату, створені користувачами (відкриті й закриті)

Revision ID: 0009
Revises: 0008

chat_rooms.owner_id (NULL для системних кімнат), chat_rooms.is_private, таблиця chat_room_members.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0009'
down_revision: Union[str, Sequence[str], None] = '0008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('chat_rooms') as batch:
        batch.add_column(sa.Column('owner_id', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('is_private', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.create_foreign_key('fk_chat_rooms_owner_id', 'users', ['owner_id'], ['id'], ondelete='SET NULL')
        batch.create_index('ix_chat_rooms_owner_id', ['owner_id'])
    op.create_table(
        'chat_room_members',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('room_id', sa.Integer(), sa.ForeignKey('chat_rooms.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('created_at', sa.BigInteger(), nullable=True),
        sa.UniqueConstraint('room_id', 'user_id', name='uq_chat_room_member'),
    )
    op.create_index('ix_chat_room_members_room_id', 'chat_room_members', ['room_id'])
    op.create_index('ix_chat_room_members_user_id', 'chat_room_members', ['user_id'])


def downgrade() -> None:
    op.drop_index('ix_chat_room_members_user_id', table_name='chat_room_members')
    op.drop_index('ix_chat_room_members_room_id', table_name='chat_room_members')
    op.drop_table('chat_room_members')
    with op.batch_alter_table('chat_rooms') as batch:
        batch.drop_index('ix_chat_rooms_owner_id')
        batch.drop_constraint('fk_chat_rooms_owner_id', type_='foreignkey')
        batch.drop_column('is_private')
        batch.drop_column('owner_id')

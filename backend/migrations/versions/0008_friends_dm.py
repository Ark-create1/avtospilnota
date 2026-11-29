"""друзі й особисті повідомлення

Revision ID: 0008
Revises: 0007

users.friend_code (секретний код друга) з унікальним індексом, таблиці friendships і direct_messages.
Наявним користувачам коди видаються тут же.
"""
import secrets
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0008'
down_revision: Union[str, Sequence[str], None] = '0007'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _code() -> str:
    s = "".join(secrets.choice(ALPHABET) for _ in range(8))
    return f"AS-{s[:4]}-{s[4:]}"


def upgrade() -> None:
    with op.batch_alter_table('users') as batch:
        batch.add_column(sa.Column('friend_code', sa.String(length=16), nullable=True))
    bind = op.get_bind()
    used = set()
    for (uid,) in bind.execute(sa.text("SELECT id FROM users")).fetchall():
        code = _code()
        while code in used:
            code = _code()
        used.add(code)
        bind.execute(sa.text("UPDATE users SET friend_code = :c WHERE id = :i"), {"c": code, "i": uid})
    op.create_index('ix_users_friend_code', 'users', ['friend_code'], unique=True)

    op.create_table(
        'friendships',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('requester_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('addressee_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False, server_default='pending'),
        sa.Column('created_at', sa.BigInteger(), nullable=True),
        sa.Column('responded_at', sa.BigInteger(), nullable=True),
        sa.UniqueConstraint('requester_id', 'addressee_id', name='uq_friendship_pair'),
    )
    op.create_index('ix_friendships_requester_id', 'friendships', ['requester_id'])
    op.create_index('ix_friendships_addressee_id', 'friendships', ['addressee_id'])

    op.create_table(
        'direct_messages',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('sender_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('recipient_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('timestamp', sa.BigInteger(), nullable=True),
        sa.Column('read_at', sa.BigInteger(), nullable=True),
    )
    op.create_index('ix_dm_pair', 'direct_messages', ['sender_id', 'recipient_id', 'id'])
    op.create_index('ix_direct_messages_recipient_id', 'direct_messages', ['recipient_id'])
    op.create_index('ix_direct_messages_timestamp', 'direct_messages', ['timestamp'])


def downgrade() -> None:
    op.drop_table('direct_messages')
    op.drop_table('friendships')
    op.drop_index('ix_users_friend_code', table_name='users')
    with op.batch_alter_table('users') as batch:
        batch.drop_column('friend_code')

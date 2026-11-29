"""кімнати чату

Revision ID: 0007
Revises: 0006

Таблиця chat_rooms, колонка chat_messages.room_id, стандартні кімнати; наявні повідомлення переходять у «Загальну».
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0007'
down_revision: Union[str, Sequence[str], None] = '0006'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ROOMS = [
    ('general', 'Загальна', 'Усе про авто й життя спільноти', 'ti-messages', False),
    ('vag', 'VAG', 'Volkswagen, Audi, Škoda, SEAT', 'ti-car', False),
    ('bmw', 'BMW', 'BMW, MINI та їхні хвороби', 'ti-steering-wheel', False),
    ('diagnostics', 'Діагностика', 'Помилки, сканери, ЕБУ, адаптації', 'ti-activity', False),
    ('buying', 'Купівля авто', 'Огляд перед купівлею, ціни, перевірка історії', 'ti-shopping-cart', False),
    ('offtopic', 'Офтопік', 'Розмови не про ремонт', 'ti-coffee', False),
    ('announcements', 'Оголошення', 'Новини й технічні повідомлення від адміністрації', 'ti-speakerphone', True),
]


def upgrade() -> None:
    rooms = op.create_table(
        'chat_rooms',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('slug', sa.String(length=40), nullable=False),
        sa.Column('title', sa.String(length=60), nullable=False),
        sa.Column('description', sa.String(length=200), nullable=True),
        sa.Column('icon', sa.String(length=40), nullable=True),
        sa.Column('position', sa.Integer(), nullable=True),
        sa.Column('read_only', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_at', sa.BigInteger(), nullable=True),
    )
    op.create_index('ix_chat_rooms_slug', 'chat_rooms', ['slug'], unique=True)
    op.bulk_insert(rooms, [
        {'slug': s, 'title': t, 'description': d, 'icon': i, 'position': pos, 'read_only': ro, 'created_at': 0}
        for pos, (s, t, d, i, ro) in enumerate(ROOMS)
    ])
    with op.batch_alter_table('chat_messages') as batch:
        batch.add_column(sa.Column('room_id', sa.Integer(), nullable=True))
        batch.create_foreign_key('fk_chat_messages_room_id', 'chat_rooms', ['room_id'], ['id'])
        batch.create_index('ix_chat_messages_room_id', ['room_id'])
    op.execute("UPDATE chat_messages SET room_id = (SELECT id FROM chat_rooms WHERE slug = 'general')")


def downgrade() -> None:
    with op.batch_alter_table('chat_messages') as batch:
        batch.drop_index('ix_chat_messages_room_id')
        batch.drop_constraint('fk_chat_messages_room_id', type_='foreignkey')
        batch.drop_column('room_id')
    op.drop_index('ix_chat_rooms_slug', table_name='chat_rooms')
    op.drop_table('chat_rooms')

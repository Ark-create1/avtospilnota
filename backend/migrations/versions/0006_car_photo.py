"""фото авто

Revision ID: 0006
Revises: 0005

Додано cars.photo: головне фото авто (URL або стиснене зображення data:image/).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0006'
down_revision: Union[str, Sequence[str], None] = '0005'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cars', sa.Column('photo', sa.Text(), nullable=True, server_default=''))


def downgrade() -> None:
    with op.batch_alter_table('cars') as batch:
        batch.drop_column('photo')

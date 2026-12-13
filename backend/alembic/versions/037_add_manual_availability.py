"""add manual availability overrides to books

Revision ID: 037
Revises: 036
Create Date: 2026-12-13

"""
from alembic import op
import sqlalchemy as sa

revision = '037'
down_revision = '036'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'books',
        sa.Column('ebook_manually_available', sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        'books',
        sa.Column('audiobook_manually_available', sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade():
    op.drop_column('books', 'audiobook_manually_available')
    op.drop_column('books', 'ebook_manually_available')

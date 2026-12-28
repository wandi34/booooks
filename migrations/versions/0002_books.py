"""Books"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "books",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("subtitle", sa.Text),
        sa.Column("authors", ARRAY(sa.Text), nullable=False),
        sa.Column("isbn13", sa.Text, unique=True),
        sa.Column("published_year", sa.Integer),
        sa.Column("first_published_year", sa.Integer),
        sa.Column("publisher", sa.Text),
        sa.Column("language", sa.Text),
        sa.Column("page_count", sa.Integer),
        sa.Column("description", sa.Text),
        sa.Column("owned_print", sa.Boolean, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )


def downgrade() -> None:
    op.drop_table("books")

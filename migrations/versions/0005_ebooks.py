"""Ebook files"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ebook_files",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "book_id", sa.Integer, sa.ForeignKey("books.id", ondelete="SET NULL"), index=True
        ),
        sa.Column("path", sa.Text, nullable=False, unique=True),
        sa.Column("size", sa.BigInteger, nullable=False),
        sa.Column("modified_ns", sa.BigInteger, nullable=False),
        sa.Column("sha256", sa.Text, nullable=False, index=True),
        sa.Column("title", sa.Text),
        sa.Column("authors", ARRAY(sa.Text), nullable=False),
        sa.Column("isbn13", sa.Text),
        sa.Column("missing", sa.Boolean, nullable=False),
        sa.Column("ignored", sa.Boolean, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )


def downgrade() -> None:
    op.drop_table("ebook_files")

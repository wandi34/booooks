"""Reading data and quotes"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "books", sa.Column("is_read", sa.Boolean, nullable=False, server_default=sa.false())
    )
    op.add_column("books", sa.Column("read_on", sa.Date))
    op.add_column("books", sa.Column("rating", sa.Integer))
    op.add_column("books", sa.Column("comments", sa.Text))
    op.create_check_constraint("books_rating_check", "books", "rating BETWEEN 1 AND 5")
    op.create_check_constraint("books_read_on_check", "books", "is_read OR read_on IS NULL")
    op.create_table(
        "quotes",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "book_id",
            sa.Integer,
            sa.ForeignKey("books.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("page", sa.Text),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )


def downgrade() -> None:
    op.drop_table("quotes")
    for name in ("comments", "rating", "read_on", "is_read"):
        op.drop_column("books", name)

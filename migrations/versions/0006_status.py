"""Reading status instead of a read mark"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("books", sa.Column("status", sa.Text))
    op.execute("UPDATE books SET status = 'read' WHERE is_read")
    op.drop_constraint("books_read_on_check", "books")
    op.drop_column("books", "is_read")
    op.create_check_constraint(
        "books_status_check", "books", "status IN ('want', 'reading', 'read')"
    )
    op.create_check_constraint(
        "books_read_on_check", "books", "read_on IS NULL OR coalesce(status, '') = 'read'"
    )


def downgrade() -> None:
    op.add_column(
        "books", sa.Column("is_read", sa.Boolean, nullable=False, server_default=sa.false())
    )
    op.execute("UPDATE books SET is_read = true WHERE status = 'read'")
    op.drop_constraint("books_read_on_check", "books")
    op.drop_constraint("books_status_check", "books")
    op.drop_column("books", "status")
    op.create_check_constraint("books_read_on_check", "books", "is_read OR read_on IS NULL")

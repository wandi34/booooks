"""Remember which ebook files were already looked up automatically"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "ebook_files",
        sa.Column("auto_checked", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    # The reader has already decided about these.
    op.execute("UPDATE ebook_files SET auto_checked = true WHERE book_id IS NOT NULL OR ignored")


def downgrade() -> None:
    op.drop_column("ebook_files", "auto_checked")

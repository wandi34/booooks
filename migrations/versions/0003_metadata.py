"""Origin and cover of a book"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name in ("source", "source_id", "cover_path"):
        op.add_column("books", sa.Column(name, sa.Text))


def downgrade() -> None:
    for name in ("source", "source_id", "cover_path"):
        op.drop_column("books", name)

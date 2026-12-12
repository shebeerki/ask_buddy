"""batch subject

Spec 017: an optional subject on each upload of class materials (ADR 0022).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-12 10:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: Union[str, Sequence[str], None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("upload_batches", sa.Column("subject", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("upload_batches", "subject")

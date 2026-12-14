"""same content under another name

Spec 019, ADR 0025: one uploader may have the same content in a class under different file names.
The duplicate rule becomes (owner, class, content hash, file name ignoring case).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-14 10:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: Union[str, Sequence[str], None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("uq_documents_owner_id_class_id_content_hash", "documents", type_="unique")
    op.create_index(
        "uq_documents_owner_class_hash_filename",
        "documents",
        ["owner_id", "class_id", "content_hash", sa.text("lower(filename)")],
        unique=True,
        postgresql_nulls_not_distinct=True,
    )


def downgrade() -> None:
    # Fails if an uploader now has the same content twice in one class: delete the copies first.
    op.drop_index("uq_documents_owner_class_hash_filename", table_name="documents")
    op.create_unique_constraint(
        "uq_documents_owner_id_class_id_content_hash",
        "documents",
        ["owner_id", "class_id", "content_hash"],
        postgresql_nulls_not_distinct=True,
    )

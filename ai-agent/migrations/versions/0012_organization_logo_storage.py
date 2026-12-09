"""allow resized organization logos to be stored as image data URLs

Revision ID: 0012
Revises: 0011
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None


def upgrade() -> None:
    with op.batch_alter_table("organizations") as batch:
        batch.alter_column(
            "logo_url",
            existing_type=sa.String(length=500),
            type_=sa.Text(),
            existing_nullable=True,
        )


def downgrade() -> None:
    op.execute(sa.text("UPDATE organizations SET logo_url = NULL WHERE length(logo_url) > 500"))
    with op.batch_alter_table("organizations") as batch:
        batch.alter_column(
            "logo_url",
            existing_type=sa.Text(),
            type_=sa.String(length=500),
            existing_nullable=True,
        )

"""add organizations and scope roles/users to them

Revision ID: 0011
Revises: 0010
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None

DEFAULT_ORGANIZATION_ID = "org-default"
ORGANIZATION_PERMISSIONS = (
    ("organizations", "view"),
    ("organizations", "create"),
    ("organizations", "update"),
    ("organizations", "delete"),
)


def upgrade() -> None:
    now = datetime.now(timezone.utc)
    op.create_table(
        "organizations",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("logo_url", sa.String(length=500), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("email", sa.String(length=200), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_organizations")),
    )
    op.create_index(op.f("ix_organizations_slug"), "organizations", ["slug"], unique=True)
    op.create_index(op.f("ix_organizations_is_active"), "organizations", ["is_active"], unique=False)

    bind = op.get_bind()
    organizations = sa.table(
        "organizations",
        sa.column("id", sa.String),
        sa.column("name", sa.String),
        sa.column("slug", sa.String),
        sa.column("description", sa.Text),
        sa.column("is_active", sa.Boolean),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    bind.execute(
        organizations.insert().values(
            id=DEFAULT_ORGANIZATION_ID,
            name="سازمان پیش‌فرض",
            slug="default",
            description="سازمان پیش‌فرض برای نقش‌ها و کاربران موجود.",
            is_active=True,
            created_at=now,
            updated_at=now,
        )
    )

    op.add_column("roles", sa.Column("organization_id", sa.String(length=64), nullable=True))
    op.add_column("users", sa.Column("organization_id", sa.String(length=64), nullable=True))
    op.create_index(op.f("ix_roles_organization_id"), "roles", ["organization_id"], unique=False)
    op.create_index(op.f("ix_users_organization_id"), "users", ["organization_id"], unique=False)

    op.execute(
        sa.text("UPDATE roles SET organization_id = :organization_id WHERE organization_id IS NULL").bindparams(
            organization_id=DEFAULT_ORGANIZATION_ID
        )
    )
    op.execute(
        sa.text("UPDATE users SET organization_id = :organization_id WHERE organization_id IS NULL").bindparams(
            organization_id=DEFAULT_ORGANIZATION_ID
        )
    )

    with op.batch_alter_table("roles") as batch:
        batch.alter_column(
            "organization_id",
            existing_type=sa.String(length=64),
            nullable=False,
        )
        batch.create_foreign_key(
            op.f("fk_roles_organization_id_organizations"),
            "organizations",
            ["organization_id"],
            ["id"],
            ondelete="RESTRICT",
        )
    with op.batch_alter_table("users") as batch:
        batch.create_foreign_key(
            op.f("fk_users_organization_id_organizations"),
            "organizations",
            ["organization_id"],
            ["id"],
            ondelete="SET NULL",
        )

    for role_code, grants in (
        ("super_admin", ORGANIZATION_PERMISSIONS),
        ("employee", (("organizations", "view"),)),
    ):
        role_id = bind.execute(
            sa.text("SELECT id FROM roles WHERE code = :code"),
            {"code": role_code},
        ).scalar_one_or_none()
        if role_id is None:
            continue
        for resource, action in grants:
            exists = bind.execute(
                sa.text(
                    """
                    SELECT 1 FROM role_permissions
                    WHERE role_id = :role_id AND resource = :resource AND action = :action
                    """
                ),
                {"role_id": role_id, "resource": resource, "action": action},
            ).first()
            if not exists:
                bind.execute(
                    sa.text(
                        """
                        INSERT INTO role_permissions (role_id, resource, action)
                        VALUES (:role_id, :resource, :action)
                        """
                    ),
                    {"role_id": role_id, "resource": resource, "action": action},
                )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM role_permissions WHERE resource = 'organizations'"))
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint(op.f("fk_users_organization_id_organizations"), type_="foreignkey")
    with op.batch_alter_table("roles") as batch:
        batch.drop_constraint(op.f("fk_roles_organization_id_organizations"), type_="foreignkey")
    op.drop_index(op.f("ix_users_organization_id"), table_name="users")
    op.drop_index(op.f("ix_roles_organization_id"), table_name="roles")
    op.drop_column("users", "organization_id")
    op.drop_column("roles", "organization_id")
    op.drop_index(op.f("ix_organizations_is_active"), table_name="organizations")
    op.drop_index(op.f("ix_organizations_slug"), table_name="organizations")
    op.drop_table("organizations")

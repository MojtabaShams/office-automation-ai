from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.role import Role
from app.models.user import User

DEFAULT_ORGANIZATION_ID = "org-default"
DEFAULT_ORGANIZATION_SLUG = "default"


def get_organization(db: Session, organization_id: str) -> Organization | None:
    return db.get(Organization, organization_id)


def get_organization_by_slug(db: Session, slug: str) -> Organization | None:
    return db.scalar(select(Organization).where(func.lower(Organization.slug) == slug.lower()))


def list_organizations(db: Session, *, active_only: bool = False) -> list[Organization]:
    statement = select(Organization)
    if active_only:
        statement = statement.where(Organization.is_active.is_(True))
    return list(db.scalars(statement.order_by(Organization.name.asc())))


def create_organization(
    db: Session,
    *,
    name: str,
    slug: str,
    logo_url: str | None,
    address: str | None,
    phone: str | None,
    email: str | None,
    description: str | None,
    is_active: bool,
) -> Organization:
    organization = Organization(
        name=name,
        slug=slug,
        logo_url=logo_url,
        address=address,
        phone=phone,
        email=email,
        description=description,
        is_active=is_active,
    )
    db.add(organization)
    db.commit()
    db.refresh(organization)
    return organization


def update_organization(
    db: Session,
    organization: Organization,
    changes: dict[str, object],
) -> Organization:
    for field, value in changes.items():
        setattr(organization, field, value)
    db.commit()
    db.refresh(organization)
    return organization


def count_users(db: Session, organization_id: str) -> int:
    return int(
        db.scalar(select(func.count()).select_from(User).where(User.organization_id == organization_id))
        or 0
    )


def count_roles(db: Session, organization_id: str) -> int:
    return int(
        db.scalar(select(func.count()).select_from(Role).where(Role.organization_id == organization_id))
        or 0
    )


def delete_organization(db: Session, organization: Organization) -> None:
    db.delete(organization)
    db.commit()


def ensure_default_organization(db: Session) -> Organization:
    organization = get_organization(db, DEFAULT_ORGANIZATION_ID)
    if organization is not None:
        return organization
    organization = get_organization_by_slug(db, DEFAULT_ORGANIZATION_SLUG)
    if organization is not None:
        return organization

    organization = Organization(
        id=DEFAULT_ORGANIZATION_ID,
        name="سازمان پیش‌فرض",
        slug=DEFAULT_ORGANIZATION_SLUG,
        description="سازمان پیش‌فرض برای نقش‌ها و کاربران موجود.",
        is_active=True,
    )
    db.add(organization)
    db.commit()
    db.refresh(organization)
    return organization

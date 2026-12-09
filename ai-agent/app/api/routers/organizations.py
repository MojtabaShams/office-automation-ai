"""Organization management endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.dependencies import db_session, require_any_permission, require_permission
from app.models.user import User
from app.schemas.common import ok
from app.schemas.organizations import OrganizationCreateRequest, OrganizationUpdateRequest
from app.services import organization_service

router = APIRouter(prefix="/api/organizations", tags=["organizations"])


@router.get("")
def list_organizations(
    active_only: bool = Query(default=False),
    _: User = Depends(
        require_any_permission(
            ("organizations", "view"),
            ("employees", "view"),
            ("roles", "view"),
        )
    ),
    db: Session = Depends(db_session),
) -> dict:
    organizations = organization_service.list_organizations(db, active_only=active_only)
    return ok("فهرست سازمان‌ها", organizations=organizations, count=len(organizations))


@router.post("")
def create_organization(
    req: OrganizationCreateRequest,
    _: User = Depends(require_permission("organizations", "create")),
    db: Session = Depends(db_session),
) -> dict:
    organization = organization_service.create_organization(
        db,
        name=req.name,
        slug=req.slug,
        logo_url=req.logo_url,
        address=req.address,
        phone=req.phone,
        email=req.email,
        description=req.description,
        is_active=req.is_active,
    )
    return ok("سازمان ایجاد شد.", organization=organization)


@router.patch("/{organization_id}")
def update_organization(
    organization_id: str,
    req: OrganizationUpdateRequest,
    _: User = Depends(require_permission("organizations", "update")),
    db: Session = Depends(db_session),
) -> dict:
    organization = organization_service.get_organization_or_404(db, organization_id)
    updated = organization_service.update_organization(
        db,
        organization,
        req.model_dump(exclude_unset=True),
    )
    return ok("اطلاعات سازمان به‌روزرسانی شد.", organization=updated)


@router.delete("/{organization_id}")
def delete_organization(
    organization_id: str,
    _: User = Depends(require_permission("organizations", "delete")),
    db: Session = Depends(db_session),
) -> dict:
    organization = organization_service.get_organization_or_404(db, organization_id)
    deleted = organization_service.delete_organization(db, organization)
    return ok("سازمان حذف شد.", **deleted)

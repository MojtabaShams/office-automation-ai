"""Organization management and organization-scoped role/user data."""

from __future__ import annotations

import base64
import binascii
import re
from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import Conflict, NotFound, ValidationError
from app.core.serialization import iso
from app.models.organization import Organization
from app.repositories import organization_repo

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
_LOGO_DATA_URL_RE = re.compile(r"^data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/]+={0,2})$")


def organization_payload(db: Session, organization: Organization) -> dict[str, Any]:
    return {
        "id": organization.id,
        "name": organization.name,
        "slug": organization.slug,
        "logoUrl": organization.logo_url or "",
        "address": organization.address or "",
        "phone": organization.phone or "",
        "email": organization.email or "",
        "description": organization.description or "",
        "isActive": organization.is_active,
        "userCount": organization_repo.count_users(db, organization.id),
        "roleCount": organization_repo.count_roles(db, organization.id),
        "createdAt": iso(organization.created_at),
        "updatedAt": iso(organization.updated_at),
    }


def list_organizations(db: Session, *, active_only: bool = False) -> list[dict[str, Any]]:
    return [
        organization_payload(db, organization)
        for organization in organization_repo.list_organizations(db, active_only=active_only)
    ]


def get_organization_or_404(db: Session, organization_id: str) -> Organization:
    organization = organization_repo.get_organization(db, organization_id)
    if organization is None:
        raise NotFound("سازمان موردنظر یافت نشد.")
    return organization


def _clean_name(value: str) -> str:
    name = " ".join(value.split())
    if len(name) < 2:
        raise ValidationError("نام سازمان باید حداقل ۲ نویسه باشد.")
    return name


def _clean_slug(value: str) -> str:
    slug = value.strip().lower()
    if not _SLUG_RE.fullmatch(slug):
        raise ValidationError("کد سازمان باید فقط شامل حروف کوچک انگلیسی، عدد و خط تیره باشد.")
    return slug


def _clean_optional(value: str | None, limit: int) -> str | None:
    cleaned = (value or "").strip()
    if len(cleaned) > limit:
        raise ValidationError("یکی از فیلدهای سازمان بیش از حد طولانی است.")
    return cleaned or None


def _clean_logo_url(value: str | None) -> str | None:
    cleaned = (value or "").strip()
    if not cleaned:
        return None

    if not cleaned.startswith("data:"):
        return _clean_optional(cleaned, 500)

    match = _LOGO_DATA_URL_RE.fullmatch(cleaned)
    if match is None:
        raise ValidationError("تصویر سازمان باید یک تصویر PNG، JPG یا WebP معتبر باشد.")

    try:
        image_bytes = base64.b64decode(match.group(2), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValidationError("داده تصویر سازمان معتبر نیست.") from exc

    if len(image_bytes) > 300_000:
        raise ValidationError("حجم تصویر سازمان بیش از حد مجاز است.")

    mime_type = match.group(1)
    if mime_type == "png":
        valid_signature = image_bytes.startswith(b"\x89PNG\r\n\x1a\n")
    elif mime_type == "jpeg":
        valid_signature = image_bytes.startswith(b"\xff\xd8\xff")
    else:
        valid_signature = (
            len(image_bytes) >= 12
            and image_bytes.startswith(b"RIFF")
            and image_bytes[8:12] == b"WEBP"
        )
    if not valid_signature:
        raise ValidationError("قالب تصویر سازمان با محتوای فایل مطابقت ندارد.")

    return cleaned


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
) -> dict[str, Any]:
    cleaned_name = _clean_name(name)
    cleaned_slug = _clean_slug(slug)
    if organization_repo.get_organization_by_slug(db, cleaned_slug):
        raise Conflict("سازمانی با این کد قبلاً ثبت شده است.")

    cleaned_email = _clean_optional(email, 200)
    if cleaned_email and not _EMAIL_RE.fullmatch(cleaned_email):
        raise ValidationError("قالب ایمیل سازمان معتبر نیست.")

    organization = organization_repo.create_organization(
        db,
        name=cleaned_name,
        slug=cleaned_slug,
        logo_url=_clean_logo_url(logo_url),
        address=_clean_optional(address, 1000),
        phone=_clean_optional(phone, 32),
        email=cleaned_email.lower() if cleaned_email else None,
        description=_clean_optional(description, 2000),
        is_active=is_active,
    )
    return organization_payload(db, organization)


def update_organization(
    db: Session,
    organization: Organization,
    updates: dict[str, Any],
) -> dict[str, Any]:
    changes: dict[str, object] = {}
    if "name" in updates:
        changes["name"] = _clean_name(updates["name"])
    if "slug" in updates:
        slug = _clean_slug(updates["slug"])
        duplicate = organization_repo.get_organization_by_slug(db, slug)
        if duplicate is not None and duplicate.id != organization.id:
            raise Conflict("سازمانی با این کد قبلاً ثبت شده است.")
        changes["slug"] = slug
    if "logo_url" in updates:
        changes["logo_url"] = _clean_logo_url(updates["logo_url"])
    for field, limit in (
        ("address", 1000),
        ("phone", 32),
        ("email", 200),
        ("description", 2000),
    ):
        if field in updates:
            value = _clean_optional(updates[field], limit)
            if field == "email" and value and not _EMAIL_RE.fullmatch(value):
                raise ValidationError("قالب ایمیل سازمان معتبر نیست.")
            changes[field] = value.lower() if field == "email" and value else value
    if "is_active" in updates:
        changes["is_active"] = updates["is_active"]

    organization_repo.update_organization(db, organization, changes)
    return organization_payload(db, organization)


def delete_organization(db: Session, organization: Organization) -> dict[str, Any]:
    user_count = organization_repo.count_users(db, organization.id)
    role_count = organization_repo.count_roles(db, organization.id)
    if user_count or role_count:
        raise Conflict(
            f"این سازمان {user_count} کاربر و {role_count} نقش دارد؛ ابتدا وابستگی‌ها را جابه‌جا کنید."
        )
    payload = {"id": organization.id, "name": organization.name}
    organization_repo.delete_organization(db, organization)
    return payload

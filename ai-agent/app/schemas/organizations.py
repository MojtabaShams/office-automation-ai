"""Organization management request schemas."""

from __future__ import annotations

from pydantic import AliasChoices, Field

from .common import APIModel


class OrganizationCreateRequest(APIModel):
    name: str = Field(min_length=2, max_length=120)
    slug: str = Field(
        min_length=3,
        max_length=80,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
        validation_alias=AliasChoices("slug", "code"),
    )
    logo_url: str | None = Field(
        default=None,
        max_length=400_000,
        validation_alias=AliasChoices("logo_url", "logoUrl"),
    )
    address: str | None = Field(default=None, max_length=1000)
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    is_active: bool = Field(default=True, validation_alias=AliasChoices("is_active", "isActive"))


class OrganizationUpdateRequest(APIModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    slug: str | None = Field(
        default=None,
        min_length=3,
        max_length=80,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
        validation_alias=AliasChoices("slug", "code"),
    )
    logo_url: str | None = Field(
        default=None,
        max_length=400_000,
        validation_alias=AliasChoices("logo_url", "logoUrl"),
    )
    address: str | None = Field(default=None, max_length=1000)
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = Field(default=None, validation_alias=AliasChoices("is_active", "isActive"))

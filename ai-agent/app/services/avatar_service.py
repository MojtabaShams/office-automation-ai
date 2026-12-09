"""Validation shared by profile and admin user-avatar updates."""

from __future__ import annotations

import re

from app.core.exceptions import ValidationError

_AVATAR_DATA_URL = re.compile(r"data:image/(?:png|jpe?g|webp);base64,[A-Za-z0-9+/=\s]+")
AVATAR_MAX_CHARS = 380_000


def validate_avatar_data_url(avatar: str | None) -> str | None:
    if avatar is None or avatar == "":
        return None
    if len(avatar) > AVATAR_MAX_CHARS or _AVATAR_DATA_URL.fullmatch(avatar) is None:
        raise ValidationError(
            "تصویر پروفایل معتبر نیست؛ یک تصویر JPG، PNG یا WebP انتخاب کنید."
        )
    return avatar

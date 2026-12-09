"""Built-in forms rendered by the chat UI before a user is authenticated.

These are *not* stored in the database: they are part of the conversation contract and
are injected by the chat API (``status="auth_required"``) so the frontend can reuse its
inline form renderer without any special casing.
"""

from __future__ import annotations


def login_form() -> dict:
    return {
        "form_id": "login",
        "title": "ورود به میز خدمت",
        "submit_label": "ورود",
        "fields": [
            {
                "name": "mobile",
                "label": "شماره موبایل",
                "type": "tel",
                "required": True,
                "placeholder": "09xxxxxxxxx",
                "pattern": "^09[0-9]{9}$",
            },
            {
                "name": "password",
                "label": "رمز عبور",
                "type": "password",
                "required": True,
                "placeholder": "••••••••",
            },
        ],
        "footer_links": [{"action": "show_register", "label": "حساب کاربری ندارید؟ ثبت‌نام کنید"}],
    }


def register_form() -> dict:
    return {
        "form_id": "register",
        "title": "ثبت‌نام در میز خدمت",
        "submit_label": "ایجاد حساب",
        "fields": [
            {"name": "full_name", "label": "نام و نام خانوادگی", "type": "text", "required": True},
            {
                "name": "username",
                "label": "نام کاربری",
                "type": "text",
                "required": True,
                "minLength": 3,
                "maxLength": 32,
                "pattern": "^[A-Za-z0-9._-]{3,32}$",
                "placeholder": "مثال: sara_ahmadi",
                "helpText": "۳ تا ۳۲ نویسه؛ فقط حروف انگلیسی، عدد، نقطه، خط تیره یا زیرخط.",
            },
            {
                "name": "national_id",
                "label": "کد ملی",
                "type": "text",
                "required": True,
                "placeholder": "۱۰ رقم",
                "minLength": 10,
                "maxLength": 10,
                "pattern": "^[0-9]{10}$",
                "helpText": "دقیقاً ۱۰ رقم فارسی یا انگلیسی، بدون فاصله یا جداکننده.",
            },
            {
                "name": "mobile",
                "label": "شماره موبایل",
                "type": "tel",
                "required": True,
                "placeholder": "09xxxxxxxxx",
                "pattern": "^09[0-9]{9}$",
            },
            {
                "name": "password",
                "label": "رمز عبور",
                "type": "password",
                "required": True,
                "minLength": 8,
                "helpText": "حداقل ۸ نویسه و شامل دست‌کم یک حرف، یک عدد و یک نماد باشد.",
            },
            {
                "name": "password_confirm",
                "label": "تکرار رمز عبور",
                "type": "password",
                "required": True,
                "minLength": 8,
            },
        ],
        "footer_links": [{"action": "show_login", "label": "قبلاً ثبت‌نام کرده‌اید؟ وارد شوید"}],
    }

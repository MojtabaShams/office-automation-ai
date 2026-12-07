"""Lightweight scope checks for deterministic, no-LLM turns."""

from __future__ import annotations

import re
import unicodedata

_ADMIN_INTENTS = {
    "track",
    "process_continue",
    "process_stop",
    "process_request",
    "form_request",
    "mission_request",
    "leave_request",
    "leave_request_slots",
    "knowledge",
    "construction_permit",
    "auth_login",
    "auth_register",
}

_ADMIN_TERMS = (
    "مرخصی",
    "ماموریت",
    "اضافه کاری",
    "اضافه‌کاری",
    "فرم",
    "درخواست اداری",
    "پیگیری",
    "کد پیگیری",
    "قانون",
    "مقررات",
    "آیین نامه",
    "آیین‌نامه",
    "مدارک",
    "پروانه",
    "کارمند",
    "اداره",
    "اداری",
    "سازمان",
    "بیمه",
    "بازنشستگی",
    "ساعت کاری",
    "حقوق و دستمزد",
)

_OUT_OF_SCOPE_PATTERNS = (
    re.compile(
        r"(?:ساعت\s*(?:چنده|چند(?:\s*(?:است|هست))?|الان|اکنون)|"
        r"الان\s*ساعت|وقت\s*چنده|what\s+time\s+is\s+it|current\s+time)"
    ),
    re.compile(
        r"(?:تاریخ\s*امروز|امروز\s*چندمه|امروز\s*چندم\s*است|"
        r"what\s+is\s+today'?s\s+date)"
    ),
    re.compile(
        r"(?:هوا\s*(?:چطوره|چطور\s*(?:است|هست)|چه\s*طوره)|آب\s*و\s*هوا|"
        r"پیش[‌ ]بینی\s*هوا|\bweather\b)"
    ),
    re.compile(r"(?:(?:یه|یک)?\s*جوک|لطیفه|\btell\s+me\s+a\s+joke\b|\bjoke\b)"),
    re.compile(
        r"(?:حالت\s*چطوره|چه\s*خبر|چطوری\s*\??|\bhow\s+are\s+you\b)"
    ),
    re.compile(r"(?:سیاست|انتخابات|حزب\s*سیاسی|\bpolitics\b|\belection\b)"),
    re.compile(
        r"(?:برنامه\s*نویسی|کدنویسی|پایتون|جاوااسکریپت|javascript|python|"
        r"کد\s*بنویس|\bprogramming\b|\bwrite\s+code\b)"
    ),
)


def _normalize(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text or "")
    return (
        normalized.replace("\u200c", " ")
        .replace("ي", "ی")
        .replace("ك", "ک")
        .lower()
        .strip()
    )


def is_administrative_query(text: str) -> bool:
    """Return whether the text contains a clear administrative-service signal."""
    normalized = _normalize(text)
    return any(term in normalized for term in _ADMIN_TERMS)


def is_out_of_scope(text: str, intent: str | None = None) -> bool:
    """Detect common non-service requests without relying on an LLM."""
    if intent in _ADMIN_INTENTS or intent == "greeting":
        return False
    normalized = _normalize(text)
    return any(pattern.search(normalized) for pattern in _OUT_OF_SCOPE_PATTERNS)

"""Bounded public web search; results are always distinct from official internal data."""

from __future__ import annotations

import html
import logging
import re
import unicodedata

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

_DDG_URL = "https://html.duckduckgo.com/html/"
_TAVILY_URL = "https://api.tavily.com/search"
_MAX_QUERY_CHARS = 500
_MAX_RESULTS = 10
_PRIVATE_VALUE_RE = re.compile(
    r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"
    r"|\bR[0-9A-F]{8}\b"
    r"|(?<!\d)(?:\+?98|0)?9\d{9}(?!\d)"
    r"|(?<!\d)\d{10}(?!\d)"
)
_WEB_SIGNAL_TERMS = (
    "وب",
    "اینترنت",
    "آنلاین",
    "جستجو کن",
    "جست‌وجو کن",
    "منبع",
    "لینک",
    "سایت",
    "آخرین",
    "جدیدترین",
    "به روز",
    "به‌روز",
    "بروزرسانی",
    "به‌روزرسانی",
    "فعلی",
    "امسال",
    "سال جاری",
    "today",
    "current",
    "latest",
    "recent",
    "up to date",
    "updated",
    "online",
    "internet",
    "web",
    "source",
)
_RESULT_RE = re.compile(
    r'<a[^>]+class="result__a"[^>]+href="(?P<url>[^"]+)"[^>]*>(?P<title>.*?)</a>'
    r'.*?<a[^>]+class="result__snippet"[^>]*>(?P<snippet>.*?)</a>',
    re.DOTALL,
)
_TAG_RE = re.compile(r"<[^>]+>")
_DIGIT_TRANSLATION = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789",
)


def enabled() -> bool:
    return bool(settings.WEB_SEARCH_ENABLED)


def _clean(raw: str) -> str:
    return " ".join(html.unescape(_TAG_RE.sub(" ", raw or "")).split())


def prepare_query(query: str) -> str:
    """Remove common account identifiers before a user query leaves the service."""
    normalized = unicodedata.normalize("NFKC", query or "").translate(_DIGIT_TRANSLATION)
    normalized = _PRIVATE_VALUE_RE.sub(" ", normalized)
    return " ".join(normalized.split())[:_MAX_QUERY_CHARS]


def requires_web(query: str) -> bool:
    """Whether the user explicitly asks for public, linked, or current information."""
    normalized = (
        unicodedata.normalize("NFKC", query or "")
        .replace("\u200c", " ")
        .replace("ي", "ی")
        .replace("ك", "ک")
        .casefold()
    )
    normalized = " ".join(normalized.split())
    return any(term.casefold() in normalized for term in _WEB_SIGNAL_TERMS)


def _duckduckgo(query: str, limit: int) -> list[dict]:
    response = httpx.post(
        _DDG_URL,
        data={"q": query},
        headers={"User-Agent": "Mozilla/5.0 (compatible; ServiceDeskBot/1.0)"},
        timeout=settings.WEB_SEARCH_TIMEOUT_SECONDS,
        follow_redirects=True,
    )
    response.raise_for_status()
    results: list[dict] = []
    for match in _RESULT_RE.finditer(response.text):
        url = html.unescape(match.group("url"))
        if "duckduckgo.com/y.js" in url:  # sponsored slot
            continue
        results.append(
            {
                "title": _clean(match.group("title")),
                "url": url,
                "snippet": _clean(match.group("snippet")),
            }
        )
        if len(results) >= limit:
            break
    return results


def _tavily(query: str, limit: int) -> list[dict]:
    response = httpx.post(
        _TAVILY_URL,
        json={
            "api_key": settings.TAVILY_API_KEY,
            "query": query,
            "max_results": limit,
            "search_depth": "basic",
            "include_answer": False,
        },
        timeout=settings.WEB_SEARCH_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Tavily returned an invalid response")
    return [
        {
            "title": str(item.get("title") or "").strip(),
            "url": str(item.get("url") or "").strip(),
            "snippet": str(item.get("content") or "").strip()[:400],
        }
        for item in (payload.get("results") or [])[:limit]
        if isinstance(item, dict) and item.get("url")
    ]


def search_with_status(
    query: str, *, limit: int | None = None
) -> tuple[list[dict], str]:
    """Return bounded results and a non-sensitive status for graceful fallback."""
    query = prepare_query(query)
    if not enabled() or len(query) < 3:
        return [], "disabled" if not enabled() else "skipped"
    count = min(max(limit or settings.WEB_SEARCH_MAX_RESULTS, 1), _MAX_RESULTS)
    try:
        if settings.TAVILY_API_KEY.strip():
            results = _tavily(query, count)
        else:
            results = _duckduckgo(query, count)
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Web search unavailable (%s)", type(exc).__name__)
        return [], "unavailable"
    return (results, "ok") if results else ([], "no_results")


def search(query: str, *, limit: int | None = None) -> list[dict]:
    """Compatibility wrapper returning only results."""
    results, _ = search_with_status(query, limit=limit)
    return results


def format_context(results: list[dict], *, start_index: int = 1) -> tuple[str, list[dict]]:
    """Render linked, numbered web sources for a synthesis prompt."""
    blocks: list[str] = []
    citations: list[dict] = []
    for offset, item in enumerate(results):
        reference = start_index + offset
        title = str(item.get("title") or item.get("url") or "منبع وب").strip()
        url = str(item.get("url") or "").strip()
        snippet = str(item.get("snippet") or "").strip()
        blocks.append(f"[{reference}] ({title})\n{snippet}\nپیوند: {url}")
        citations.append(
            {
                "reference": reference,
                "source_type": "web",
                "title": title,
                "source": "وب",
                "url": url,
                "snippet": snippet,
            }
        )
    return "\n\n---\n\n".join(blocks), citations


def search_text(query: str, *, limit: int | None = None) -> str:
    """Compact block for prompts; explicitly marked as *not* official process data."""
    if not enabled():
        return "جستجوی وب فعال نیست؛ از این محیط اطلاعات بیرونی قابل بررسی نیست."
    results, status = search_with_status(query, limit=limit)
    if not results:
        if status == "unavailable":
            return "جستجوی وب موقتاً در دسترس نیست."
        return "در جستجوی وب نتیجه مرتبطی پیدا نشد."
    context, _ = format_context(results)
    return "[اطلاعات عمومی از وب — منبع رسمی سازمان نیست]\n" + context

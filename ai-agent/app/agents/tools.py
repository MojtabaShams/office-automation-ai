"""LangChain tools exposed to the advisor.

The database session and the confirmation flag are injected through context variables by
the runner, so the LLM never sees or controls them.
"""

from __future__ import annotations

import contextvars
import json

from langchain_core.tools import tool
from sqlalchemy.orm import Session

from app.core.exceptions import Conflict, NotFound
from app.models.user import User
from app.services import (
    consultation_service,
    form_service,
    process_access_service,
    process_flow_service,
    process_service,
    submission_service,
)

from . import activity, guidance, web_search
from .search_sources import search_internal

_current_db: contextvars.ContextVar[Session | None] = contextvars.ContextVar("agent_db", default=None)
_current_user_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("agent_user", default=None)
_confirmed: contextvars.ContextVar[bool] = contextvars.ContextVar("agent_confirmed", default=False)
_base_citations: contextvars.ContextVar[list[dict]] = contextvars.ContextVar(
    "agent_base_citations", default=[]
)
_tool_citations: contextvars.ContextVar[list[dict] | None] = contextvars.ContextVar(
    "agent_tool_citations", default=None
)


def set_context(
    *,
    db: Session,
    user_id: str | None,
    confirmed: bool = False,
    citations: list[dict] | None = None,
) -> None:
    _current_db.set(db)
    _current_user_id.set(user_id)
    _confirmed.set(confirmed)
    _base_citations.set(list(citations or []))
    _tool_citations.set([])


def collected_tool_citations() -> list[dict]:
    return [dict(citation) for citation in (_tool_citations.get() or [])]


def _next_tool_reference() -> int:
    return len(_base_citations.get()) + len(_tool_citations.get() or []) + 1


def _record_tool_citations(citations: list[dict]) -> None:
    buffer = _tool_citations.get()
    if buffer is None:
        buffer = []
        _tool_citations.set(buffer)
    buffer.extend(citations)


def _require_db() -> Session | None:
    return _current_db.get()


def _process_access_error(db: Session, process_id: str) -> str | None:
    user_id = _current_user_id.get()
    user = db.get(User, user_id) if user_id else None
    try:
        row = process_service.get_definition(db, process_id)
    except NotFound:
        return f"فرایند «{process_id}» پیدا نشد."
    if user is None or not process_access_service.can_view_process(
        user, row.published_json or {}
    ):
        return "این فرایند برای نقش کاربری شما در دسترس نیست."
    return None


@tool
def search_knowledge(query: str) -> str:
    """جستجو در دانش داخلی و فرایندهای منتشرشده‌ای که نقش کاربر اجازه مشاهده آن‌ها را می‌دهد."""
    db = _require_db()
    if db is None:
        return "پایگاه دانش در دسترس نیست."
    user_id = _current_user_id.get()
    user = db.get(User, user_id) if user_id else None
    context, citations, status = search_internal(
        db, query, user=user, start_index=_next_tool_reference()
    )
    _record_tool_citations(citations)
    if not context and status == "unavailable":
        return "جستجوی پایگاه داخلی موقتاً در دسترس نیست."
    if not context:
        return "در پایگاه دانش مطلبی پیدا نشد."
    return context


@tool
def get_field_guidelines(field_name: str, form_id: str) -> str:
    """دریافت راهنمای دقیق یک فیلد از دیتابیس بر اساس نام یا برچسب آن."""
    db = _require_db()
    if db is None:
        return "پایگاه داده در دسترس نیست."
    definition = form_service.get_definition(db, form_id)
    if definition is None:
        return f"فرم «{form_id}» پیدا نشد."
    activity.record("field_guidelines")
    query = (field_name or "").strip().lower()
    persisted = form_service.get_field_guideline(db, form_id, field_name)
    if persisted:
        parts = [
            f"فیلد «{persisted.get('field_name')}»",
            f"توضیح: {persisted.get('description') or '—'}",
        ]
        if persisted.get("filling_rules"):
            parts.append(f"قاعده تکمیل: {persisted['filling_rules']}")
        if persisted.get("examples"):
            parts.append(f"نمونه: {persisted['examples']}")
        return "\n".join(parts)
    for field in definition.fields:
        name = str(field.get("name") or "").lower()
        label = str(field.get("label") or "").lower()
        if query and (query in name or query in label):
            guidance = field.get("helpText") or field.get("help_text") or "راهنمایی ثبت‌شده‌ای برای این فیلد وجود ندارد."
            return (
                f"فیلد «{field.get('label') or field.get('name')}» "
                f"(شناسه {field.get('name')})\nراهنمای دیتابیس: {guidance}"
            )
    return "فیلد موردنظر در این فرم پیدا نشد."


def get_field_guidance(form_id: str, field_query: str) -> str:
    """Compatibility wrapper for callers using the original guidance tool name."""
    return get_field_guidelines.invoke(
        {"field_name": field_query, "form_id": form_id}
    )


@tool
def get_my_submissions() -> str:
    """دریافت آخرین درخواست‌های ثبت‌شده کاربر جاری به همراه کد پیگیری و وضعیت."""
    db = _require_db()
    user_id = _current_user_id.get()
    if db is None or not user_id:
        return "برای مشاهده درخواست‌ها ابتدا باید وارد حساب کاربری شوید."
    activity.record("db_submissions")
    return submission_service.summary_for_user(db, user_id)


@tool
def show_form(form_id: str, prefill: dict | None = None) -> str:
    """Deprecated: forms may only be opened inside a process stepper."""
    return "فرم مستقل باز نمی‌شود؛ لطفاً نام فرایند مربوط را مشخص کنید."


@tool
def list_published_processes() -> str:
    """فهرست فرایندهای منتشرشده‌ای که نقش کاربر اجازه مشاهده آن‌ها را می‌دهد."""
    db = _require_db()
    if db is None:
        return "پایگاه داده در دسترس نیست."
    activity.record("db_processes")
    user_id = _current_user_id.get()
    user = db.get(User, user_id) if user_id else None
    return consultation_service.list_text(db, user)


@tool
def get_process_steps(process_id: str) -> str:
    """دریافت مراحل یک خدمت به ترتیب، همراه با راهنمای هر مرحله و واحد مسئول."""
    db = _require_db()
    if db is None:
        return "پایگاه داده در دسترس نیست."
    denied = _process_access_error(db, process_id)
    if denied:
        return denied
    user_id = _current_user_id.get()
    user = db.get(User, user_id) if user_id else None
    text = guidance.steps_text(db, process_id, user)
    if text is None:
        return (
            f"خدمتی با شناسه «{process_id}» منتشر نشده است. "
            "از list_published_processes برای دیدن شناسه‌های معتبر استفاده کن."
        )
    return text


@tool
def get_process_forms(process_id: str) -> str:
    """دریافت فرم‌های مرحله متقاضی یک خدمت همراه با راهنمای فرم، مدارک لازم و هزینه‌ها."""
    db = _require_db()
    if db is None:
        return "پایگاه داده در دسترس نیست."
    denied = _process_access_error(db, process_id)
    if denied:
        return denied
    user_id = _current_user_id.get()
    user = db.get(User, user_id) if user_id else None
    text = guidance.forms_text(db, process_id, user)
    if text is None:
        return f"خدمتی با شناسه «{process_id}» منتشر نشده است."
    return text


@tool
def search_web(query: str) -> str:
    """جستجوی اطلاعات عمومی در وب. فقط برای زمینه عمومی است، نه داده رسمی سازمان."""
    if not web_search.enabled():
        return "جستجوی وب در این محیط فعال نیست؛ فقط از داده‌های داخلی استفاده کن."
    activity.record("web")
    results, status = web_search.search_with_status(query)
    if status == "unavailable":
        return "جستجوی وب موقتاً در دسترس نیست؛ نتیجه‌ای را حدس نزن."
    if not results:
        return "نتیجه مفیدی در وب پیدا نشد."
    context, citations = web_search.format_context(
        results, start_index=_next_tool_reference()
    )
    _record_tool_citations(citations)
    return "[اطلاعات عمومی از وب — منبع رسمی سازمان نیست]\n" + context


@tool
def get_process_consultation_summary(process_id: str) -> str:
    """دریافت خلاصه مشاوره یک پروسه: مدارک لازم، هزینه‌ها، مدت تقریبی، پیش‌نیازها و مراحل."""
    db = _require_db()
    if db is None:
        return "پایگاه داده در دسترس نیست."
    denied = _process_access_error(db, process_id)
    if denied:
        return denied
    user_id = _current_user_id.get()
    user = db.get(User, user_id) if user_id else None
    row = process_service.get_definition(db, process_id)
    if user is None or not row.published_json:
        return f"پروسه‌ای با شناسه «{process_id}» منتشر نشده است."
    stepper = process_flow_service.stepper_payload(db, process_id, user=user)
    summary = consultation_service.consultation_summary(db, row)
    summary = process_access_service.filter_consultation_summary(
        summary, stepper, user
    )
    return summary.get("summaryText") or "خلاصه‌ای برای این فرایند ثبت نشده است."


@tool
def show_process(process_id: str, prefill: dict | None = None) -> str:
    """بازکردن فرایند داخل استپر پس از تأیید؛ فرم مستقل باز نکن."""
    if not _confirmed.get():
        return (
            "CONFIRMATION_REQUIRED: تأیید صریح کاربر ثبت نشده است. "
            "ابتدا خلاصه مدارک، هزینه و مراحل را بگو و بپرس آیا فرایند باز شود."
        )
    db = _require_db()
    if db is None:
        return "پایگاه داده در دسترس نیست."
    return start_process.invoke({"process_id": process_id, "prefill": prefill})


@tool
def start_process(process_id: str, prefill: dict | None = None) -> str:
    """باز کردن خدمت برای تکمیل فرم‌ها در پنل مرحله‌به‌مرحله.

    پس از تأیید، prefill را با مقادیر صریح گفتگو و شناسه فیلدها پر کن.
    """
    if not _confirmed.get():
        return (
            "CONFIRMATION_REQUIRED: تأیید صریح کاربر ثبت نشده است. "
            "ابتدا مراحل و فرم‌ها را توضیح بده و بپرس آیا فرایند باز شود."
        )
    db = _require_db()
    if db is None:
        return "پایگاه داده در دسترس نیست."
    denied = _process_access_error(db, process_id)
    if denied:
        return denied
    user_id = _current_user_id.get()
    user = db.get(User, user_id) if user_id else None
    if user is None:
        return "برای بازکردن فرایند ابتدا وارد حساب کاربری شوید."
    try:
        payload = process_flow_service.stepper_payload(db, process_id, user=user)
    except (Conflict, NotFound) as exc:
        return str(exc)
    activity.record("stepper")
    has_forms = any(
        step.get("collectsInput") and step.get("forms") for step in payload.get("steps") or []
    )
    if not has_forms:
        return "این خدمت فرمی برای تکمیل توسط متقاضی ندارد."
    if isinstance(prefill, dict) and prefill:
        return f"PROCESS_STARTED:{process_id}:PREFILL:{json.dumps(prefill, ensure_ascii=False)}"
    return f"PROCESS_STARTED:{process_id}"


@tool
def track_request(tracking_code: str) -> str:
    """پیگیری وضعیت یک درخواست بر اساس کد پیگیری. وضعیت مرحله، اقدامات در انتظار و مراحل را گزارش می‌کند."""
    db = _require_db()
    if db is None:
        return "پایگاه داده در دسترس نیست."
    activity.record("db_submissions")
    user_id = _current_user_id.get()
    return submission_service.summary_for_tracking_code(
        db, tracking_code, user_id=user_id
    )


TOOLS = [
    search_knowledge,
    list_published_processes,
    get_process_consultation_summary,
    get_process_steps,
    get_process_forms,
    search_web,
    get_my_submissions,
    track_request,
    show_process,
    start_process,
]

TOOL_MAP = {tool_.name: tool_ for tool_ in TOOLS}

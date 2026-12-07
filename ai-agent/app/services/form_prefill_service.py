"""Map explicit conversation details onto any form's fields before presentation."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from app.repositories import session_repo
from app.services import intent_service

_FIELD_SEMANTICS = (
    (
        "applicant_name",
        (
            "applicant_name",
            "full_name",
            "employee_name",
            "requester_name",
            "نام و نام خانوادگی",
        ),
    ),
    ("employee_id", ("employee_id", "employeeid", "national_id", "کد پرسنلی", "کد ملی")),
    ("mobile", ("mobile", "phone", "telephone", "contact_number", "شماره تماس", "موبایل", "تلفن")),
    ("department", ("department", "unit", "واحد", "دپارتمان")),
    ("start_date", ("start_date", "date_start", "from_date", "leave_start", "تاریخ شروع", "از تاریخ")),
    ("end_date", ("end_date", "date_end", "to_date", "leave_end", "تاریخ پایان", "تا تاریخ")),
    ("duration_days", ("duration_days", "durationdays", "leave_days", "days", "تعداد روز")),
    ("leave_type", ("leave_type", "leavetype", "request_type", "نوع مرخصی")),
    ("subject", ("subject", "topic", "title", "موضوع")),
    ("description", ("description", "complaint", "complaint_text", "details", "شرح", "توضیحات")),
    ("reason", ("reason", "cause", "دلیل", "دلیل درخواست", "علت", "علت درخواست")),
    ("purpose", ("purpose", "هدف")),
    ("destination", ("destination", "مقصد")),
    ("date", ("date", "work_date", "request_date", "تاریخ")),
    ("hours", ("hours", "hour_count", "تعداد ساعت", "ساعات")),
    ("estimated_cost", ("estimated_cost", "cost", "amount", "هزینه", "مبلغ")),
    ("address", ("address", "نشانی", "آدرس")),
    ("email", ("email", "e_mail", "ایمیل")),
)

_COMPLAINT_MARKERS = ("complaint", "شکایت", "انتقاد", "پیشنهاد")
_DRAFT_MARKER = re.compile(
    r"(?:متن(?:\s+(?:پیشنهادی|شکایت|نهایی))?|draft(?:\s+text)?|suggested text)"
    r"\s*[:：]\s*(.+)",
    re.IGNORECASE | re.DOTALL,
)
_DRAFT_FOLLOWUP = re.compile(
    r"\n\s*(?:آیا|می‌خواهید فرم|فرم را برایتان باز|"
    r"should I open the form).*$",
    re.IGNORECASE | re.DOTALL,
)
_REFERENCE_TO_DRAFT = re.compile(
    r"\b(?:send|submit|use)\s+(?:this|it)\b|"
    r"(?:همین|این(?:\s+متن)?|متن بالا).{0,20}(?:ثبت|ارسال|استفاده)|"
    r"(?:ثبت|ارسال)\s+کن",
    re.IGNORECASE,
)
_ACTION_ONLY = re.compile(
    r"^(?:بله|بلی|آره|باشه|تأیید|تایید|اوکی|yes|ok|send this|submit this|"
    r"send it|submit it|همینو ثبت کن|همین را ثبت کن|ثبتش کن|ارسال کن|"
    r"فرم را باز کن|فرم رو باز کن)[.!؟? ]*$",
    re.IGNORECASE,
)
_QUESTION_START = re.compile(
    r"^(?:how|what|where|when|why|which|can you|could you|"
    r"چطور|چگونه|چه(?:\s|$)|آیا|کدام)",
    re.IGNORECASE,
)


def _normalize(value: Any) -> str:
    return re.sub(r"[\W_]+", "", str(value or "").casefold())


def _primary_name(field: dict) -> str | None:
    for key in ("name", "slug", "id"):
        value = field.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _leaf_fields(fields: Iterable[Any]) -> list[dict]:
    result: list[dict] = []
    for field in fields or []:
        if not isinstance(field, dict):
            continue
        if field.get("type") in {"section", "group"}:
            result.extend(_leaf_fields(field.get("subFields") or field.get("fields") or []))
        elif _primary_name(field):
            result.append(field)
    return result


def _field_semantic(field: dict) -> str | None:
    identities = {
        _normalize(field.get(key))
        for key in ("name", "slug", "id")
        if field.get(key)
    }
    label = _normalize(field.get("label"))
    for canonical, aliases in _FIELD_SEMANTICS:
        normalized_aliases = {_normalize(alias) for alias in aliases}
        if identities.intersection(normalized_aliases):
            return canonical
        if label and any(
            alias and (label == alias or (len(alias) >= 4 and alias in label))
            for alias in normalized_aliases
        ):
            return canonical
    return None


def _history_value(message: Any) -> dict[str, str] | None:
    if isinstance(message, dict):
        role = message.get("role")
        content = message.get("content")
    else:
        role = getattr(message, "role", None)
        content = getattr(message, "content", None)
        if role is None:
            role = {"human": "user", "ai": "assistant"}.get(
                getattr(message, "type", None)
            )
    if role not in {"user", "assistant"} or not content:
        return None
    if not isinstance(content, str):
        content = str(content)
    return {"role": role, "content": content}


def conversation_history(
    db,
    session_id: str | None,
    *,
    fallback: Iterable[Any] = (),
    current_message: str | None = None,
) -> list[dict[str, str]]:
    """Load the complete persisted transcript, using graph messages when no session exists."""
    history: list[dict[str, str]] = []
    if db is not None and session_id:
        history = [
            item
            for item in (
                _history_value(message)
                for message in session_repo.load_messages(db, session_id)
            )
            if item is not None
        ]
    if not history:
        history = [
            item for item in (_history_value(message) for message in fallback) if item is not None
        ]
    if current_message:
        if not history or history[-1] != {"role": "user", "content": current_message}:
            history.append({"role": "user", "content": current_message})
    return history


def _labeled_values(fields: list[dict], history: list[dict[str, str]]) -> dict[str, Any]:
    extracted: dict[str, Any] = {}
    for message in history:
        if message["role"] != "user":
            continue
        for field in fields:
            target = _primary_name(field)
            if not target:
                continue
            markers = {
                str(field.get(key) or "").strip()
                for key in ("name", "slug", "id", "label")
                if str(field.get(key) or "").strip()
            }
            semantic = _field_semantic(field)
            if semantic:
                markers.update(
                    alias
                    for canonical, aliases in _FIELD_SEMANTICS
                    if canonical == semantic
                    for alias in aliases
                )
            for marker in sorted(markers, key=len, reverse=True):
                match = re.search(
                    rf"(?<!\w){re.escape(marker)}\s*[:：=]\s*([^\r\n]+)",
                    message["content"],
                    re.IGNORECASE,
                )
                if match:
                    value = match.group(1).strip().strip("\"'«» ")
                    if value:
                        extracted[target] = value
                        break
    return extracted


def _is_complaint_form(form: dict) -> bool:
    text = " ".join(
        str(form.get(key) or "")
        for key in ("form_id", "id", "title", "description", "category")
    ).casefold()
    return any(marker in text for marker in _COMPLAINT_MARKERS)


def _complaint_description(history: list[dict[str, str]]) -> str | None:
    last_user = next(
        (message["content"].strip() for message in reversed(history) if message["role"] == "user"),
        "",
    )
    references_draft = bool(_REFERENCE_TO_DRAFT.search(last_user))

    if references_draft:
        for message in reversed(history[:-1]):
            if message["role"] != "assistant":
                continue
            match = _DRAFT_MARKER.search(message["content"])
            if match:
                draft = _DRAFT_FOLLOWUP.split(match.group(1), maxsplit=1)[0]
                draft = draft.strip().strip("\"'«» ")
                if draft:
                    return draft

    complaint_context = max(
        (
            index
            for index, message in enumerate(history)
            if any(marker in message["content"].casefold() for marker in _COMPLAINT_MARKERS)
        ),
        default=-1,
    )
    for message in reversed(history[complaint_context:]):
        if message["role"] != "user":
            continue
        candidate = message["content"].strip()
        if len(candidate) < 25 or _QUESTION_START.match(candidate):
            continue
        if _ACTION_ONLY.fullmatch(candidate):
            continue
        if _REFERENCE_TO_DRAFT.fullmatch(candidate):
            continue
        if (
            any(marker in candidate.casefold() for marker in _COMPLAINT_MARKERS)
            or len(candidate) >= 60
        ):
            return candidate

    return None


def _valid_value(field: dict, value: Any) -> bool:
    if value is None or isinstance(value, (dict, list)):
        return False
    if isinstance(value, str) and not value.strip():
        return False
    options = field.get("options")
    if isinstance(options, list) and options:
        available = {
            _normalize(option.get("value") or option.get("label"))
            if isinstance(option, dict)
            else _normalize(option)
            for option in options
        }
        if _normalize(value) not in available:
            return False
    if field.get("type") in {"checkbox", "boolean"} and not isinstance(value, bool):
        return False
    return True


def _coerce_value(field: dict, value: Any, semantic: str | None) -> Any:
    if field.get("type") != "date" or not isinstance(value, str):
        return value
    entities = intent_service.extract_entities(value)
    if semantic == "start_date":
        return entities.get("start_date") or entities.get("date")
    if semantic == "end_date":
        return entities.get("end_date") or entities.get("date")
    return entities.get("date") or entities.get("start_date") or entities.get("end_date")


def prefill_form(
    form: dict,
    history: list[dict[str, str]],
    *,
    supplied: dict[str, Any] | None = None,
    user_context: dict[str, Any] | None = None,
) -> dict:
    """Merge explicit tool data, profile data and locally extracted conversation values."""
    if not isinstance(form, dict):
        return form
    fields = _leaf_fields(form.get("fields") or [])
    if supplied is None:
        supplied = form.get("prefill")
    values: dict[str, Any] = {}
    values.update({key: value for key, value in (user_context or {}).items() if value is not None})
    values.update({key: value for key, value in (supplied or {}).items() if value is not None})

    for message in history:
        if message.get("role") == "user":
            values.update(intent_service.extract_entities(message.get("content") or ""))
    values.update(_labeled_values(fields, history))

    complaint_description = (
        _complaint_description(history) if _is_complaint_form(form) else None
    )
    if complaint_description:
        values.setdefault("description", complaint_description)
        values.setdefault("complaint", complaint_description)

    normalized_values = {_normalize(key): value for key, value in values.items()}
    output: dict[str, Any] = {}
    for field in fields:
        target = _primary_name(field)
        if not target:
            continue

        candidates = [
            field.get(key)
            for key in ("name", "slug", "id", "label")
            if field.get(key)
        ]
        semantic = _field_semantic(field)
        if semantic:
            candidates.append(semantic)
            for key, aliases in _FIELD_SEMANTICS:
                if key == semantic:
                    candidates.extend(aliases)
                    break
        value = next(
            (
                normalized_values[_normalize(candidate)]
                for candidate in candidates
                if _normalize(candidate) in normalized_values
            ),
            None,
        )
        value = _coerce_value(field, value, semantic)
        if _valid_value(field, value):
            output[target] = value

    result = dict(form)
    if output:
        result["prefill"] = output
    else:
        result.pop("prefill", None)
    return result


def prefill_stepper(
    stepper: dict,
    history: list[dict[str, str]],
    *,
    user_context: dict[str, Any] | None = None,
) -> dict:
    """Apply the same field mapping to every form in an opened process stepper."""
    if not isinstance(stepper, dict):
        return stepper
    result = dict(stepper)
    steps = []
    for step in stepper.get("steps") or []:
        updated_step = dict(step)
        forms = []
        for form in step.get("forms") or []:
            forms.append(
                prefill_form(
                    form,
                    history,
                    supplied=form.get("prefill"),
                    user_context=user_context,
                )
            )
        updated_step["forms"] = forms
        steps.append(updated_step)
    result["steps"] = steps
    return result


__all__ = ["conversation_history", "prefill_form", "prefill_stepper"]

"""Form Builder Agent — separate from the helpdesk agent.

The agent's only job is to produce or refine a form definition that strictly conforms
to the official schema. It reuses shared infrastructure:

* ``app.agents.llm`` — chat model factory (ensemble GapGPT or single-model fallback)
* ``app.agents.activity`` — activity indicators
* ``app.core.database`` — session injection (the caller passes a db Session)
"""

from __future__ import annotations

import base64
import json
import logging
import mimetypes
import re
from typing import Any

import app.agents.activity as activity
from app.agents.llm import get_chat_model, get_llm

from .prompt import clarifying_prompt, system_prompt
from .tools import (
    get_example_forms,
    get_official_form_schema,
    list_payment_gateways,
    list_supported_field_types,
    validate_form_json,
)

logger = logging.getLogger(__name__)

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)
_BRACE_RE = re.compile(r"\{[\s\S]*\}")


def _extract_json(raw: str) -> dict[str, Any]:
    """Extract a JSON object from an LLM response, tolerating markdown fences."""
    candidate = raw.strip()
    match = _JSON_BLOCK_RE.search(candidate)
    if match:
        candidate = match.group(1).strip()
    try:
        payload = json.loads(candidate)
    except json.JSONDecodeError:
        match = _BRACE_RE.search(candidate)
        if not match:
            raise ValueError("پاسخ مدل حاوی یک شیء JSON معتبر نیست.")
        try:
            payload = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise ValueError("پاسخ مدل حاوی یک شیء JSON معتبر نیست.") from exc
    if not isinstance(payload, dict):
        raise ValueError("خروجی مدل یک شیء JSON نیست.")
    return payload


def _chat_model():
    """Return a chat client: ensemble first, then single-model fallback."""
    model = get_chat_model("gapgpt-default", temperature=0)
    if model is not None:
        return model
    return get_llm()


def build_form_from_description(
    *,
    description: str,
    image_bytes: bytes | None = None,
    image_filename: str | None = None,
    db,
    actor_id: str | None = None,
) -> dict[str, Any]:
    """Build a form definition from a text description and/or an image.

    Returns a dict with::

        {
            "form_json": {...},            # draft form definition (may be partial)
            "validation": {"errors": [...], "warnings": [...]},
            "clarifying_questions": [...], # non-empty when input is ambiguous
            "raw_response": "...",         # raw LLM text for debugging
        }

    When the description is ambiguous, ``form_json`` is empty and
    ``clarifying_questions`` tells the caller what to ask the user.
    """
    activity.reset()
    activity.record("prepare", "آماده‌سازی فرم…")

    schema = get_official_form_schema()
    examples = get_example_forms()
    field_types = list_supported_field_types()

    # Summarise examples for the prompt.
    example_lines = []
    for ex in examples:
        example_lines.append(
            f"- {ex.get('id')} | {ex.get('title')} ({len(ex.get('fields', []))} فیلد)"
        )
    examples_summary = "\n".join(example_lines) if example_lines else "بدون مثال."

    # --- ambiguity check -----------------------------------------------------------
    missing: list[str] = []
    if not description or not description.strip():
        missing.append("توضیح متنی فرم ارائه نشده است.")
    if image_bytes is None and not description:
        missing.append("هیچ توضیح یا تصویر ارائه نشده است.")

    if missing:
        return {
            "form_json": {},
            "validation": {"errors": [], "warnings": []},
            "clarifying_questions": missing,
            "raw_response": "",
        }

    # --- build the user message ----------------------------------------------------
    user_parts = [f"توضیح کاربر:\n{description.strip()}"]
    if image_bytes:
        user_parts.append(
            f"\n[تصویر پیوست‌شده: {image_filename or 'image'}, {len(image_bytes)} بایت. "
            f"اگر محتوای تصویر قابل درک است، از آن برای تکمیل فرم استفاده کنید.]"
        )
    user_message = "\n".join(user_parts)

    # --- call the LLM --------------------------------------------------------------
    model = _chat_model()
    if model is None:
        activity.record("model_fallback", "کلید LLM پیکربندی نشده است؛ پاسخ پیش‌فرض.")
        return {
            "form_json": {},
            "validation": {"errors": ["مدل زبانی پیکربندی نشده است."], "warnings": []},
            "clarifying_questions": [],
            "raw_response": "",
        }

    system_message = ("system", system_prompt(examples_summary, field_types))
    human_message: tuple[str, Any] = ("human", user_message)
    if image_bytes:
        # Multimodal content: gapgpt/OpenAI-compatible models accept a data URL.
        mime = mimetypes.guess_type(image_filename or "")[0] or "image/png"
        image_url = f"data:{mime};base64,{base64.b64encode(image_bytes).decode('ascii')}"
        human_message = (
            "human",
            [
                {"type": "text", "text": user_message},
                {"type": "image_url", "image_url": {"url": image_url}},
            ],
        )

    try:
        activity.record("models", "مشورت با مدل‌های هوش مصنوعی…")
        try:
            response = model.invoke([system_message, human_message])
        except Exception:
            # Some single-model fallbacks do not accept image content; retry with text
            # so a description still produces a draft.
            if not image_bytes:
                raise
            logger.warning("Form builder image call failed; retrying text-only.")
            activity.record("model_fallback", "مدل تصویر را نپذیرفت؛ تحلیل متنی انجام شد.")
            response = model.invoke([system_message, ("human", user_message)])
    except Exception as exc:  # pragma: no cover - network failure path
        logger.exception("Form Builder LLM call failed")
        activity.record("model_fallback", "ارتباط با مدل برقرار نشد.")
        return {
            "form_json": {},
            "validation": {"errors": [f"ارتباط با مدل برقرار نشد: {exc}"], "warnings": []},
            "clarifying_questions": [],
            "raw_response": "",
        }

    raw = response.content if isinstance(response.content, str) else str(response.content)

    # --- parse JSON ----------------------------------------------------------------
    try:
        form_json = _extract_json(raw)
    except ValueError as exc:
        return {
            "form_json": {},
            "validation": {"errors": [str(exc)], "warnings": []},
            "clarifying_questions": [],
            "raw_response": raw,
        }

    # --- validate ------------------------------------------------------------------
    validation = validate_form_json(form_json, db=db)

    return {
        "form_json": form_json,
        "validation": validation,
        "clarifying_questions": [],
        "raw_response": raw,
    }

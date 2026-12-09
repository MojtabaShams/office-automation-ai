"""Agent entry points: one chat turn, plus an anonymous advisory path."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from sqlalchemy.orm import Session

from app.core.config import settings
from app.services import form_prefill_service, intent_service

from . import activity
from .confirmation import looks_like_greeting
from .ensemble import run_ensemble
from .graph import build_graph
from .llm import get_llm
from .prompts import ANONYMOUS_PROMPT
from .search_sources import retrieve_sources
from .scope import is_out_of_scope
from .tools import set_context

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class AgentTurnResult:
    reply: str
    form: dict | None = None
    process: dict | None = None
    stepper: dict | None = None
    intent: str = "general"
    pending_form_id: str | None = None
    pending_process_id: str | None = None
    guidance_stage: str | None = None
    citations: list[dict] = field(default_factory=list)
    activities: list[dict] = field(default_factory=list)
    used_llm: bool = False
    answer_model: str | None = None
    ensemble_trace: str | None = None
    error: str | None = None


def _to_messages(history: list[dict], message: str) -> list:
    converted: list = []
    for item in history:
        role = item.get("role")
        content = item.get("content") or ""
        if not content:
            continue
        if role == "user":
            converted.append(HumanMessage(content=content))
        elif role == "assistant":
            converted.append(AIMessage(content=content))
    converted.append(HumanMessage(content=message))
    return converted


def _last_ai_content(messages: list) -> str:
    for item in reversed(messages):
        if isinstance(item, AIMessage) and not getattr(item, "tool_calls", None):
            return item.content if isinstance(item.content, str) else str(item.content)
    return ""


def run_agent(
    *,
    db: Session,
    user_id: str,
    session_id: str,
    history: list[dict],
    summary: str | None,
    message: str,
    pending_form_id: str | None,
    pending_process_id: str | None = None,
    guidance_stage: str | None = None,
    field_guidelines: str = "",
    reset_activity: bool = True,
) -> AgentTurnResult:
    """Execute one graph turn. Never raises: failures become a friendly reply."""
    if reset_activity:
        activity.reset()
    set_context(db=db, user_id=user_id, confirmed=False)

    state = {
        "messages": _to_messages(history, message),
        "user_id": user_id,
        "session_id": session_id,
        "summary": summary or "",
        "field_guidelines": field_guidelines,
        "pending_form_id": pending_form_id,
        "pending_process_id": pending_process_id,
        "guidance_stage": guidance_stage,
        "pending_at_start": pending_form_id,
        "confirmed": False,
        "declined": False,
        "form_payload": None,
        "process_payload": None,
        "stepper_payload": None,
        "stepper_process_id": None,
        "tool_iterations": 0,
        "citations": [],
        "internal_search_status": "ok",
        "web_search_status": "not_requested",
        "answer_model": None,
        "ensemble_trace": None,
        "used_judge": False,
    }

    try:
        result = build_graph().invoke(state, config={"configurable": {"db": db}})
    except Exception as exc:
        logger.exception("Agent turn failed for session %s", session_id)
        return AgentTurnResult(
            reply="متأسفانه در پردازش درخواست خطایی رخ داد. لطفاً دوباره تلاش کنید.",
            intent="error",
            pending_form_id=pending_form_id,
            pending_process_id=pending_process_id,
            guidance_stage=guidance_stage,
            activities=activity.collected(),
            error=str(exc),
        )

    messages = result.get("messages", [])
    reply = (result.get("reply") or _last_ai_content(messages) or "").strip()
    if not reply:
        reply = "متوجه نشدم؛ می‌توانید درخواستتان را واضح‌تر بنویسید؟"

    form_payload = result.get("form_payload")
    process_payload = result.get("process_payload")
    stepper_payload = result.get("stepper_payload")
    has_process_form = bool(
        process_payload and isinstance(process_payload.get("form"), dict)
    )
    if form_payload is not None or stepper_payload is not None or has_process_form:
        history = form_prefill_service.conversation_history(
            db,
            session_id,
            fallback=state.get("messages", []),
            current_message=message,
        )
        user_context = intent_service.get_user_profile(db, user_id)
        if form_payload is not None:
            form_payload = form_prefill_service.prefill_form(
                form_payload,
                history,
                user_context=user_context,
            )
        if stepper_payload is not None:
            stepper_payload = form_prefill_service.prefill_stepper(
                stepper_payload,
                history,
                user_context=user_context,
            )
        if process_payload and process_payload.get("form"):
            process_payload = dict(process_payload)
            process_payload["form"] = form_prefill_service.prefill_form(
                process_payload["form"],
                history,
                user_context=user_context,
            )

    return AgentTurnResult(
        reply=reply,
        form=form_payload,
        process=process_payload,
        stepper=stepper_payload,
        intent=result.get("intent") or "general",
        pending_form_id=result.get("pending_form_id"),
        pending_process_id=result.get("pending_process_id"),
        guidance_stage=result.get("guidance_stage"),
        citations=result.get("citations") or [],
        activities=activity.collected(),
        used_llm=bool(result.get("answer_model")) or get_llm() is not None,
        answer_model=result.get("answer_model"),
        ensemble_trace=result.get("ensemble_trace"),
    )


def _answer_with_llm(prompt: str, message: str) -> str:
    """Anonymous advisory answer: ensemble first, then the single-model fallback."""
    if settings.ensemble_enabled:
        turn = run_ensemble(system_prompt=prompt, messages=[HumanMessage(content=message)])
        if turn.message is not None and turn.reply.strip():
            return turn.reply.strip()
        logger.warning("Anonymous ensemble unavailable; using deterministic fallback.")
        return ""

    llm = get_llm()
    if llm is None:
        return ""
    try:
        response = llm.invoke(
            [
                SystemMessage(content=prompt),
                HumanMessage(content=message),
            ]
        )
    except Exception as exc:
        logger.warning("Anonymous LLM call failed: %s", exc)
        return ""
    content = response.content if isinstance(response.content, str) else str(response.content)
    return content.strip()


def answer_anonymous(db: Session, message: str) -> tuple[str, list[dict]]:
    """Answer a general question without persisting anything (pre-login)."""
    intent = intent_service.detect_intent(message)
    if looks_like_greeting(message):
        return (
            "سلام، وقتتون بخیر. من دستیار خدمات اداری هستم و درباره فرم‌ها، "
            "مرخصی، ماموریت و پیگیری درخواست‌ها راهنمایی می‌کنم.",
            [],
        )
    if is_out_of_scope(message, intent):
        return (
            "این موضوع خارج از حوزه خدمات اداری منه. درباره فرم‌ها، مقررات "
            "مرخصی و ماموریت یا پیگیری درخواست‌ها بپرسید.",
            [],
        )

    sources = retrieve_sources(db, message)
    content = _answer_with_llm(
        ANONYMOUS_PROMPT.format(
            context=sources.context or "—",
            internal_search_status=sources.internal_status,
            web_search_status=sources.web_status,
        ),
        message,
    )
    if content:
        references = {int(number) for number in re.findall(r"\[(\d+)\]", content)}
        return content, [
            {**citation, "reference": citation.get("reference", index)}
            for index, citation in enumerate(sources.citations, start=1)
            if int(citation.get("reference", index)) in references
        ]

    if sources.citations:
        excerpt = sources.context.split("[1]", 1)[-1].strip()[:500].strip()
        return (
            f"{excerpt} [1]\n\nبرای ثبت درخواست یا مشاهده فرم‌ها، لطفاً وارد حساب کاربری خود شوید.",
            sources.citations[:1],
        )
    if sources.web_status == "unavailable":
        return (
            "اطلاعات داخلی مرتبطی پیدا نشد و جستجوی وب موقتاً در دسترس نیست. "
            "برای ثبت درخواست یا مشاهده فرم‌ها وارد حساب کاربری شوید.",
            [],
        )
    if sources.web_status == "disabled":
        return (
            "اطلاعات داخلی مرتبطی پیدا نکردم و جستجوی وب در این محیط فعال نیست. "
            "برای ثبت درخواست یا مشاهده فرم‌ها وارد حساب کاربری شوید.",
            [],
        )
    return (
        "برای ثبت درخواست یا مشاهده فرم‌ها ابتدا وارد حساب کاربری خود شوید. "
        "اگر سؤال عمومی دارید، آن را بپرسید تا راهنمایی‌تان کنم.",
        sources.citations,
    )

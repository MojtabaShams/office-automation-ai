"""LangGraph nodes: intent routing, retrieval, advising, confirmation and presentation."""

from __future__ import annotations

import json
import logging
import re

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from sqlalchemy.orm import Session

from app.core.config import settings
from app.services import (
    consultation_service,
    form_service,
    process_access_service,
    process_flow_service,
    process_service,
    submission_service,
)
from app.models.user import User

from . import activity, guidance
from .confirmation import CONFIRM, DECLINE, UNCLEAR, detect_confirmation, looks_like_greeting
from .ensemble import describe as describe_ensemble, run_ensemble
from .agentscope_team import answer_with_agentscope_team
from .llm import get_llm
from .prompts import CONFIRMATION_CLASSIFIER_PROMPT, SYSTEM_PROMPT
from .search_sources import retrieve_sources
from .scope import is_out_of_scope
from .state import AgentState
from .tools import TOOL_MAP, TOOLS, collected_tool_citations, set_context

logger = logging.getLogger(__name__)

_TRACKING_RE = re.compile(r"\bR[0-9A-F]{8}\b", re.IGNORECASE)
_FORM_KEYWORDS = (
    "فرم",
    "درخواست",
    "ثبت نام",
    "ثبت‌نام",
    "مرخصی",
    "ماموریت",
    "اضافه کاری",
    "اضافه‌کاری",
    "شکایت",
    "پیشنهاد",
    "انتقاد",
    "پروانه ساختمانی",
    "پرونده",
    "خدمت",
)
_KNOWLEDGE_KEYWORDS = (
    "قانون",
    "مقررات",
    "آیین",
    "مدارک",
    "مراحل",
    "شرایط",
    "چطور",
    "چگونه",
    "چیست",
    "؟",
    "?",
)
def _config_db(config: RunnableConfig) -> Session | None:
    configurable = (config or {}).get("configurable") or {}
    return configurable.get("db")


def _last_human_content(messages: list) -> str:
    for message in reversed(list(messages or [])):
        if isinstance(message, HumanMessage):
            return message.content if isinstance(message.content, str) else str(message.content)
    return ""


def _last_ai_content(messages: list, *, skip_tool_calls: bool = True) -> str:
    for message in reversed(list(messages or [])):
        if isinstance(message, AIMessage):
            if skip_tool_calls and getattr(message, "tool_calls", None):
                continue
            return message.content if isinstance(message.content, str) else str(message.content)
    return ""


def _form_title(db: Session, form_id: str | None) -> str:
    if not form_id or db is None:
        return "—"
    form = form_service.get_form(db, form_id)
    return form["title"] if form else form_id


def _process_title(db: Session, process_id: str | None) -> str:
    if not process_id or db is None:
        return "—"
    for row in consultation_service.list_published(db):
        if row["id"] == process_id:
            return f"{row['title']} ({process_id})"
    return process_id


def _prefill_from_sentinel(output: str, prefix: str) -> dict | None:
    parts = output.split(":", 2)
    if len(parts) < 3 or not parts[2].startswith("PREFILL:"):
        return None
    try:
        prefill = json.loads(parts[2][len("PREFILL:"):])
    except json.JSONDecodeError:
        logger.warning("Invalid prefill payload in %s sentinel", prefix)
        return None
    return prefill if isinstance(prefill, dict) else None


# --------------------------------------------------------------------------- routing
def intent_router(state: AgentState, config: RunnableConfig) -> dict:
    db = _config_db(config)
    text = _last_human_content(state.get("messages", []))
    lowered = text.lower()
    pending = state.get("pending_form_id")
    pending_process = state.get("pending_process_id")
    stage = state.get("guidance_stage")

    if _TRACKING_RE.search(text) or "پیگیری" in lowered or "وضعیت درخواست" in lowered:
        return {"intent": "track"}

    if looks_like_greeting(text):
        return {"intent": "greeting"}

    # A process is waiting for progressive guidance: "بله" advances exactly one stage.
    if pending_process and stage:
        answer = detect_confirmation(text)
        if answer == CONFIRM:
            return {"intent": "process_continue"}
        if answer == DECLINE:
            return {"intent": "process_stop"}
        wants_next = {
            guidance.STAGE_OVERVIEW: ("مرحله", "مراحل", "گام"),
            guidance.STAGE_STEPS: ("فرم", "فرم‌ها", "مدارک", "مدرک", "هزینه"),
            guidance.STAGE_FORMS: ("شروع", "باز کن", "بازش کن"),
        }.get(stage, ())
        if wants_next and any(keyword in lowered for keyword in wants_next):
            return {"intent": "process_continue"}

    if is_out_of_scope(text):
        return {"intent": "out_of_scope"}

    knowledge_question = any(keyword in lowered for keyword in _KNOWLEDGE_KEYWORDS)
    form_action = any(
        marker in lowered
        for marker in ("ثبت", "درخواست بدم", "درخواست ثبت", "بگیرم", "باز کن", "پر کنم")
    )
    if knowledge_question and not form_action:
        return {"intent": "knowledge"}

    user = db.get(User, state.get("user_id")) if db is not None and state.get("user_id") else None
    # Match against the global published catalogue first. If matching were restricted
    # to this user's stages, a missing match would be indistinguishable from an RBAC denial.
    process_id = guidance.match_process(db, text) if db is not None else None
    if process_id:
        row = process_service.get_definition(db, process_id)
        if row is None or not row.published_json:
            return {"intent": "process_not_found"}
        if user is None or not process_access_service.can_view_process(user, row.published_json or {}):
            return {"intent": "process_forbidden", "pending_process_id": process_id}
        if "ماموریت" in lowered:
            return {"intent": "mission_request", "pending_process_id": process_id}
        return {"intent": "process_request", "pending_process_id": process_id}

    if any(keyword in lowered for keyword in _FORM_KEYWORDS):
        return {
            "intent": "process_not_found" if db is not None else "process_unavailable"
        }
    return {"intent": "general"}


def route_after_intent(state: AgentState) -> str:
    return "confirmation_gate" if state.get("intent") in {"confirm", "decline"} else "retrieve"


# ------------------------------------------------------------------------ retrieval
def retrieve(state: AgentState, config: RunnableConfig) -> dict:
    db = _config_db(config)
    if db is None:
        return {
            "context": "",
            "citations": [],
            "internal_search_status": "unavailable",
            "web_search_status": "not_requested",
        }

    message = _last_human_content(state.get("messages", []))
    if state.get("intent") in {"process_unavailable", "process_forbidden", "process_not_found"}:
        return {"context": "", "citations": []}
    intent = state.get("intent")
    if intent in {
        "greeting",
        "out_of_scope",
        "track",
        "process_continue",
        "process_stop",
        "process_request",
        "process_forbidden",
        "process_not_found",
        "form_request",
        "mission_request",
    }:
        # Workflow turns use database state instead of knowledge retrieval.
        return {"context": "", "citations": []}
    if len(message.strip()) < 3:
        return {"context": "", "citations": []}
    pending_title = _form_title(db, state.get("pending_form_id"))
    query = message if pending_title == "—" else f"{message} {pending_title}"

    user = db.get(User, state.get("user_id")) if state.get("user_id") else None
    sources = retrieve_sources(db, query, user=user)

    return {
        "context": sources.context,
        "citations": sources.citations,
        "query": query,
        "internal_search_status": sources.internal_status,
        "web_search_status": sources.web_status,
    }


# --------------------------------------------------------------------------- advisor
def advisor(state: AgentState, config: RunnableConfig) -> dict:
    db = _config_db(config)

    # Progressive process guidance is deterministic: it reads the published snapshot and
    # asks one question at a time, whether or not an LLM is configured.
    if db is not None:
        guided = guidance.turn(db, state)
        if guided is not None:
            return {
                "messages": [AIMessage(content=guided["reply"])],
                "reply": guided["reply"],
                "pending_process_id": guided.get("pending_process_id"),
                "guidance_stage": guided.get("guidance_stage"),
                "pending_form_id": guided.get("pending_form_id"),
                "stepper_payload": guided.get("stepper"),
                "citations": guided.get("citations") or [],
            }

    if state.get("intent") == "process_unavailable":
        return {
            "messages": [
                AIMessage(
                    content="در حال حاضر امکان بررسی فهرست فرایندها وجود ندارد؛ بنابراین هنوز نمی‌توانم علت را به سطح دسترسی یا نبود فرایند نسبت بدهم."
                )
            ],
            "pending_form_id": None,
            "pending_process_id": None,
            "guidance_stage": None,
        }
    if state.get("intent") == "process_forbidden":
        process_title = _process_title(db, state.get("pending_process_id"))
        detail = (
            f"فرایند «{process_title}» ثبت شده است، اما برای نقش کاربری شما در دسترس نیست؛ "
            "نقش شما به مرحله‌های این فرایند دسترسی ندارد."
            if process_title != "—"
            else "این فرایند برای نقش کاربری شما در دسترس نیست."
        )
        return {
            "messages": [
                AIMessage(
                    content=f"{detail} دسترسی بخش‌های پنل مدیریت به‌تنهایی جایگزین دسترسی نقش در مرحله‌های فرایند نمی‌شود."
                )
            ],
            "pending_form_id": None,
            "pending_process_id": None,
            "guidance_stage": None,
        }
    if state.get("intent") == "process_not_found":
        published = process_flow_service.published_processes(db) if db is not None else []
        if not published:
            reply = (
                "در حال حاضر هیچ فرایند منتشرشده‌ای در سامانه ثبت نشده است؛ "
                "بنابراین هنوز امکان باز کردن این خدمت وجود ندارد. این موضوع به سطح دسترسی شما مربوط نیست."
            )
        else:
            reply = (
                "در کاتالوگ فعلی فرایند منتشرشده‌ای با این موضوع پیدا نکردم؛ "
                "این به معنی نداشتن دسترسی شما نیست. لطفاً نام خدمت را دقیق‌تر بگویید "
                "یا از مدیر سامانه بخواهید فرایند مربوط را ثبت و منتشر کند."
            )
        return {
            "messages": [AIMessage(content=reply)],
            "pending_form_id": None,
            "pending_process_id": None,
            "guidance_stage": None,
        }

    messages = list(state.get("messages", []))
    pending = None
    pending_title = "—"

    if state.get("intent") in {"greeting", "out_of_scope"}:
        activity.record("model_fallback")
        return {
            "messages": [AIMessage(content=_fallback_reply(state, db))],
            "pending_form_id": pending,
            "citations": [],
        }

    system_prompt = SYSTEM_PROMPT.format(
        context=state.get("context") or "—",
        internal_search_status=state.get("internal_search_status") or "ok",
        web_search_status=state.get("web_search_status") or "not_requested",
        field_guidelines=state.get("field_guidelines") or "—",
        forms_summary="فقط از فرایندهای منتشرشده استفاده کن؛ فرم‌ها فقط داخل مرحله‌های فرایند نمایش داده می‌شوند.",
        processes_summary=consultation_service.list_text(
            db,
            db.get(User, state.get("user_id")) if db is not None and state.get("user_id") else None,
        ) if db is not None else "—",
        summary=state.get("summary") or "—",
        pending_form="—",
        asked_for_confirmation="خیر",
        pending_process=_process_title(db, state.get("pending_process_id")),
        guidance_stage=state.get("guidance_stage") or "—",
    )

    llm = get_llm()
    if settings.ensemble_enabled:
        # Multi-model ensemble: Gemini, ChatGPT and Claude answer in parallel through
        # GapGPT; structured actions are voted on and the prose is judged.
        turn = run_ensemble(
            system_prompt=system_prompt,
            messages=messages,
            tools=TOOLS,
            intent=state.get("intent") or "",
        )
        trace = describe_ensemble(turn)
        if turn.message is not None:
            logger.info("Advisor ensemble: %s", trace)
            return _finalize_advisor(
                turn.message,
                state,
                db,
                pending,
                messages,
                extra={
                    "answer_model": turn.answer_model,
                    "ensemble_trace": trace,
                    "used_judge": turn.judged,
                },
            )
        logger.warning("Every ensemble member failed; falling back. %s", trace)
        activity.record("model_fallback")
        reply = _fallback_reply(state, db)
        return {
            "messages": [AIMessage(content=reply)],
            "pending_form_id": pending,
            "citations": _citations_in_reply(reply, state.get("citations") or []),
        }

    if llm is None:
        activity.record("model_fallback")
        reply = _fallback_reply(state, db)
        return {
            "messages": [AIMessage(content=reply)],
            "pending_form_id": pending,
            "citations": _citations_in_reply(reply, state.get("citations") or []),
        }

    try:
        response = llm.bind_tools(list(TOOL_MAP.values())).invoke(
            [SystemMessage(content=system_prompt), *messages]
        )
    except Exception as exc:
        logger.exception("Advisor LLM call failed: %s", exc)
        activity.record("model_fallback")
        reply = _fallback_reply(state, db)
        return {
            "messages": [AIMessage(content=reply)],
            "pending_form_id": pending,
            "citations": _citations_in_reply(reply, state.get("citations") or []),
        }

    return _finalize_advisor(response, state, db, pending, messages)


def _finalize_advisor(
    response: AIMessage,
    state: AgentState,
    db: Session | None,
    pending: str | None,
    messages: list,
    extra: dict | None = None,
) -> dict:
    """Shared post-processing for the ensemble and single-model paths."""
    content = response.content if isinstance(response.content, str) else str(response.content)
    if settings.AGENTSCOPETEAM_ENABLED:
        specialist_reply = answer_with_agentscope_team(
            f"پاسخ پیشنهادی فعلی را برای کاربر فارسی، دقیق و حرفه‌ای کامل کن؛ "
            f"اقدام‌های ساختاریافته را حذف یا تغییر نده و شماره ارجاع‌ها و پیوندها را "
            f"دقیقاً حفظ کن. منبع یا ادعای تازه اضافه نکن:\n{content}",
        )
        if specialist_reply:
            response = AIMessage(
                content=specialist_reply,
                tool_calls=list(getattr(response, "tool_calls", None) or []),
            )
            content = specialist_reply
    tool_calls = list(getattr(response, "tool_calls", None) or [])
    if not content.strip():
        # An action-only answer must never reach the panel as an empty bubble.
        content = _fallback_reply(state, db)
        response = AIMessage(content=content, tool_calls=tool_calls)
    citations = _citations_in_reply(content, state.get("citations") or [])
    return {
        "messages": [response],
        "pending_form_id": pending,
        "citations": citations,
        **(extra or {}),
    }


def route_after_advisor(state: AgentState) -> str:
    messages = state.get("messages", [])
    if not messages:
        return "confirmation_gate"
    last = messages[-1]
    tool_calls = getattr(last, "tool_calls", None) or []
    if tool_calls and state.get("tool_iterations", 0) < settings.AGENT_MAX_TOOL_ITERATIONS:
        return "tools"
    return "confirmation_gate"


# ---------------------------------------------------------------------------- tools
def tool_executor(state: AgentState, config: RunnableConfig) -> dict:
    db = _config_db(config)
    last = state.get("messages", [])[-1] if state.get("messages") else None
    tool_calls = getattr(last, "tool_calls", None) or []
    if db is None:
        return {"tool_iterations": state.get("tool_iterations", 0) + 1}

    set_context(
        db=db,
        user_id=state.get("user_id"),
        confirmed=bool(state.get("confirmed")),
        citations=state.get("citations") or [],
    )
    tool_messages: list[ToolMessage] = []
    form_payload = state.get("form_payload")
    stepper_process_id = state.get("stepper_process_id")
    stepper_prefill = state.get("stepper_prefill")
    pending = state.get("pending_form_id")

    for call in tool_calls:
        name = call.get("name")
        args = call.get("args") or {}
        call_id = call.get("id")
        tool = TOOL_MAP.get(name)

        if tool is None:
            output = f"ابزار ناشناخته: {name}"
        else:
            try:
                output = str(tool.invoke(args))
            except Exception as exc:
                logger.warning("Tool %s failed: %s", name, exc)
                output = f"خطا در اجرای ابزار: {exc}"

        if output.startswith("PROCESS_STARTED:"):
            # Structured action: the client opens the multi-step wizard for this process.
            parts = output.split(":", 2)
            stepper_process_id = parts[1]
            stepper_prefill = _prefill_from_sentinel(output, "PROCESS_STARTED")
            pending = None

        tool_messages.append(ToolMessage(content=output, tool_call_id=call_id))

    return {
        "messages": tool_messages,
        "form_payload": form_payload,
        "process_payload": None,
        "stepper_process_id": stepper_process_id,
        "stepper_prefill": stepper_prefill,
        "pending_form_id": pending,
        "citations": [*(state.get("citations") or []), *collected_tool_citations()],
        "tool_iterations": state.get("tool_iterations", 0) + 1,
    }


# ------------------------------------------------------------------ confirmation gate
def _classify_with_llm(state: AgentState, db: Session) -> str:
    """Second gate for ambiguous replies; only used when a form was already pending."""
    message = _last_human_content(state.get("messages", []))
    if not message or len(message) > 120:
        return UNCLEAR

    previous_question = _last_ai_content(state.get("messages", []))
    if "؟" not in previous_question and "?" not in previous_question:
        return UNCLEAR  # the assistant never asked for confirmation

    llm = get_llm()
    if llm is None:
        return UNCLEAR

    prompt = CONFIRMATION_CLASSIFIER_PROMPT.format(
        form_title=_form_title(db, state.get("pending_at_start")),
        last_question=previous_question[-500:],
        user_message=message,
    )
    try:
        response = llm.invoke([HumanMessage(content=prompt)])
    except Exception as exc:
        logger.warning("Confirmation classifier failed: %s", exc)
        return UNCLEAR

    raw = response.content if isinstance(response.content, str) else str(response.content)
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        return UNCLEAR
    try:
        decision = str(json.loads(match.group(0)).get("decision", UNCLEAR)).lower()
    except json.JSONDecodeError:
        return UNCLEAR
    return decision if decision in {CONFIRM, DECLINE} else UNCLEAR


def confirmation_gate(state: AgentState, config: RunnableConfig) -> dict:
    db = _config_db(config)
    intent = state.get("intent")
    pending = state.get("pending_form_id")

    if intent == "confirm":
        return {"confirmed": True}
    if intent == "decline":
        return {"declined": True}

    # Only an *already pending* form may be confirmed through the LLM fallback; a brand-new
    # form request in this same turn must never be auto-confirmed.
    if pending and pending == state.get("pending_at_start") and db is not None:
        decision = _classify_with_llm(state, db)
        if decision == CONFIRM:
            return {"confirmed": True}
        if decision == DECLINE:
            return {"declined": True}
    return {}


# --------------------------------------------------------------------------- presenter
def form_presenter(state: AgentState, config: RunnableConfig) -> dict:
    db = _config_db(config)
    pending = state.get("pending_form_id") or state.get("pending_at_start")

    if state.get("declined"):
        return {
            "reply": "خیلی خب، فرایند را باز نمی‌کنم. هر وقت خواستید بگویید تا کمکتان کنم.",
            "pending_form_id": None,
            "pending_process_id": None,
            "guidance_stage": None,
            "form_payload": None,
            "process_payload": None,
            "stepper_payload": None,
        }

    if state.get("confirmed"):
        return {
            "reply": "فرم مستقل باز نمی‌شود؛ لطفاً نام فرایند مربوط را مشخص کنید.",
            "pending_form_id": None,
        }

    if state.get("form_payload"):
        return {
            "reply": "فرم مستقل باز نمی‌شود؛ لطفاً نام فرایند مربوط را مشخص کنید.",
            "form_payload": None,
            "pending_form_id": None,
        }

    stepper = state.get("stepper_payload")
    if stepper is None and state.get("stepper_process_id") and db is not None:
        try:
            user = db.get(User, state.get("user_id")) if state.get("user_id") else None
            stepper = process_flow_service.stepper_payload(
                db,
                str(state["stepper_process_id"]),
                prefill=state.get("stepper_prefill"),
                user=user,
            )
        except Exception as exc:
            logger.warning("Stepper payload failed: %s", exc)
            stepper = None
        if stepper is not None:
            note = (
                f"فرایند «{stepper['title']}» را باز کردم؛ فرم‌ها را مرحله‌به‌مرحله پر کنید "
                "و در پایان ثبت کنید."
            )
            base = _last_ai_content(state.get("messages", [])).strip()
            return {
                "reply": f"{base}\n\n{note}" if base else note,
                "stepper_payload": stepper,
                "pending_process_id": stepper["process_id"],
                "guidance_stage": guidance.STAGE_STEPPER,
                "pending_form_id": None,
            }

    reply = _last_ai_content(state.get("messages", []))
    return {"reply": reply or "متوجه نشدم؛ می‌خواهید درباره کدام خدمت یا فرم راهنمایی بگیرید؟"}


# --------------------------------------------------------------------------- fallbacks
def _fallback_reply(state: AgentState, db: Session | None) -> str:
    """Deterministic answer when no LLM is configured (or the LLM call failed)."""
    intent = state.get("intent")
    pending = state.get("pending_form_id")
    human = _last_human_content(state.get("messages", []))

    if intent == "greeting":
        return (
            "سلام، وقتتون بخیر. من دستیار خدمات اداری هستم و درباره فرم‌ها، "
            "مرخصی، ماموریت و پیگیری درخواست‌ها راهنمایی می‌کنم."
        )
    if intent == "out_of_scope" or is_out_of_scope(human, intent):
        return (
            "این موضوع خارج از حوزه خدمات اداری منه. درباره فرم‌ها، مقررات "
            "مرخصی و ماموریت یا پیگیری درخواست‌ها بپرسید."
        )

    if intent == "track" and db is not None and state.get("user_id"):
        return submission_service.summary_for_user(db, state["user_id"])

    # A file-only turn: acknowledge the upload instead of guessing an answer.
    if "[فایل‌های پیوست]" in human:
        question = human.split("[فایل‌های پیوست]", 1)[0].strip()
        if not question:
            return (
                "فایل شما دریافت و ذخیره شد. بگویید با آن چه کار کنم؛ مثلاً خلاصه‌اش کنم "
                "یا برای ثبت درخواست استفاده کنم."
            )

    context = (state.get("context") or "").strip()
    if context and intent in {"knowledge", "general"}:
        excerpt = context.split("\n\n---", 1)[0].strip()
        if len(excerpt) > 560:
            excerpt = excerpt[:557].rsplit(" ", 1)[0] + "..."
        return excerpt

    if intent == "knowledge":
        web_status = state.get("web_search_status")
        if web_status == "unavailable":
            return (
                "اطلاعات داخلی مرتبطی پیدا نشد و جستجوی وب موقتاً در دسترس نیست؛ "
                "برای پاسخ دقیق‌تر با کارشناس واحد مربوطه تماس بگیرید."
            )
        if web_status == "disabled":
            return (
                "اطلاعات داخلی مرتبطی پیدا نکردم و جستجوی وب در این محیط فعال نیست؛ "
                "برای پاسخ دقیق‌تر با کارشناس واحد مربوطه تماس بگیرید."
            )
        if web_status == "no_results":
            return (
                "اطلاعات داخلی مرتبطی پیدا نکردم و در جستجوی وب هم نتیجه‌ای به دست نیامد؛ "
                "برای پاسخ دقیق‌تر با کارشناس واحد مربوطه تماس بگیرید."
            )
        return "اطلاعات مرتبطی در منابع داخلی پیدا نکردم؛ برای پاسخ دقیق‌تر با کارشناس واحد مربوطه تماس بگیرید."

    return "می‌توانم درباره خدمات و فرایندهای اداری راهنمایی کنم؛ نام فرم یا موضوع درخواستتان را بفرمایید."


def _citations_in_reply(reply: str, citations: list[dict]) -> list[dict]:
    """Keep only source references explicitly used in the answer."""
    referenced = {int(number) for number in re.findall(r"\[(\d+)\]", reply)}
    return [
        {**citation, "reference": citation.get("reference", index)}
        for index, citation in enumerate(citations, start=1)
        if int(citation.get("reference", index)) in referenced
    ]

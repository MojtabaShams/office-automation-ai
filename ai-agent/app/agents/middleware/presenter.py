"""Presenter: turn the finished turn into a reply plus an optional process stepper.

The presenter is the only place that decides what the user actually sees. Standalone forms
are rejected; process forms are rendered only through the role-filtered stepper.
"""

from __future__ import annotations

import logging

from langchain_core.runnables import RunnableConfig

from app.models.user import User
from app.services import process_flow_service

from ..backends import session_for
from . import guidance
from ._utils import last_ai_content
from .base import AgentMiddleware, StateUpdates

logger = logging.getLogger(__name__)


def form_presenter(state: dict, config: RunnableConfig) -> StateUpdates:
    """Assemble the final reply and the payloads the chat panel renders."""
    db = session_for(config)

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
                db, str(state["stepper_process_id"]), user=user
            )
        except Exception as exc:
            logger.warning("Stepper payload failed: %s", exc)
            stepper = None
        if stepper is not None:
            note = (
                f"فرایند «{stepper['title']}» را باز کردم؛ فرم‌ها را مرحله‌به‌مرحله پر کنید "
                "و در پایان ثبت کنید."
            )
            base = last_ai_content(state.get("messages", [])).strip()
            return {
                "reply": f"{base}\n\n{note}" if base else note,
                "stepper_payload": stepper,
                "pending_process_id": stepper["process_id"],
                "guidance_stage": guidance.STAGE_STEPPER,
                "pending_form_id": None,
            }

    reply = last_ai_content(state.get("messages", []))
    return {"reply": reply or "متوجه نشدم؛ می‌خواهید درباره کدام خدمت یا فرم راهنمایی بگیرید؟"}


class PresenterMiddleware(AgentMiddleware):
    """Terminal step: one reply, plus the form/process/stepper payloads."""

    name = "PresenterMiddleware"

    def run(self, state: dict, config: RunnableConfig) -> StateUpdates:
        return form_presenter(state, config)


__all__ = ["PresenterMiddleware", "form_presenter"]

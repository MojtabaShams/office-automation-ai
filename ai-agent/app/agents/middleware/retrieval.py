"""Retrieval: put the knowledge base in front of the model before it answers.

Retrieval runs as its own step rather than as a tool the model may or may not call,
because the service desk must never answer a rules question from the model's own memory.
Intents that cannot benefit (greetings, tracking, guidance confirmations) skip the
round-trip, and a retrieval failure degrades to an empty context instead of failing the
turn.
"""

from __future__ import annotations

import logging

from langchain_core.runnables import RunnableConfig
from sqlalchemy.exc import SQLAlchemyError

from app.models.user import User

from ..backends import DbBackend, session_for
from ._utils import last_human_content
from ..search_sources import retrieve_sources
from .base import AgentMiddleware, StateUpdates

logger = logging.getLogger(__name__)

#: Intents that never benefit from a knowledge round-trip.
_SKIP_INTENTS = frozenset(
    {
        "greeting",
        "track",
        "process_continue",
        "process_stop",
        "process_request",
        "form_request",
        "mission_request",
        "process_unavailable",
        "out_of_scope",
    }
)


def retrieve(state: dict, config: RunnableConfig) -> StateUpdates:
    """Search internal sources first and use public web results only when appropriate."""
    db = session_for(config)
    if db is None:
        return {
            "context": "",
            "citations": [],
            "internal_search_status": "unavailable",
            "web_search_status": "not_requested",
        }

    message = last_human_content(state.get("messages", []))
    if state.get("intent") in _SKIP_INTENTS:
        return {"context": "", "citations": []}
    if len(message.strip()) < 3:
        return {"context": "", "citations": []}

    backend = DbBackend(db)
    pending_title = backend.form_title(state.get("pending_form_id"))
    query = message if pending_title == "—" else f"{message} {pending_title}"

    try:
        user = db.get(User, state.get("user_id")) if state.get("user_id") else None
        sources = retrieve_sources(db, query, user=user)
    except SQLAlchemyError as exc:
        logger.warning("Search source assembly failed (%s)", type(exc).__name__)
        return {
            "context": "",
            "citations": [],
            "query": query,
            "internal_search_status": "unavailable",
            "web_search_status": "not_requested",
        }

    return {
        "context": sources.context,
        "citations": sources.citations,
        "query": query,
        "internal_search_status": sources.internal_status,
        "web_search_status": sources.web_status,
    }


class RetrievalMiddleware(AgentMiddleware):
    """Graph step between routing and the model phase."""

    name = "RetrievalMiddleware"

    def run(self, state: dict, config: RunnableConfig) -> StateUpdates:
        return retrieve(state, config)


__all__ = ["RetrievalMiddleware", "retrieve"]

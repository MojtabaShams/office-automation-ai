"""Coordinated internal and public search for one agent turn."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.exceptions import Conflict, NotFound
from app.knowledge import RetrievedChunk
from app.models.user import User
from app.services import (
    consultation_service,
    knowledge_service,
    process_access_service,
    process_flow_service,
    process_service,
)

from . import activity, guidance, web_search

logger = logging.getLogger(__name__)


def _format_internal_context(chunks: list[RetrievedChunk], start_index: int) -> str:
    return "\n\n---\n\n".join(
        f"[{start_index + offset}] ({chunk.title})\n{chunk.content}"
        for offset, chunk in enumerate(chunks)
    )


@dataclass(slots=True)
class SearchBundle:
    context: str = ""
    citations: list[dict] = field(default_factory=list)
    internal_status: str = "ok"
    web_status: str = "not_requested"


def _process_record_context(
    db: Session, query: str, user: User | None
) -> tuple[str, dict] | None:
    """Search only published processes visible to this user."""
    if user is None:
        return None

    process_id = guidance.match_process(db, query, user)
    if not process_id:
        return None

    row = process_service.get_definition(db, process_id)
    if not row.published_json or not process_access_service.can_view_process(
        user, row.published_json
    ):
        return None

    stepper = process_flow_service.stepper_payload(db, process_id, user=user)
    summary = consultation_service.consultation_summary(db, row)
    summary = process_access_service.filter_consultation_summary(summary, stepper, user)
    content = str(summary.get("summaryText") or "").strip()
    if not content:
        return None

    citation = {
        "source_type": "internal_record",
        "title": str(row.title),
        "source": f"فرایند منتشرشده ({row.code})",
        "record_id": str(row.id),
    }
    return content, citation


def search_internal(
    db: Session, query: str, *, user: User | None = None, start_index: int = 1
) -> tuple[str, list[dict], str]:
    """Search vector/lexical knowledge and the authorized published process catalog."""
    contexts: list[str] = []
    citations: list[dict] = []
    status = "ok"

    try:
        activity.record("knowledge")
        _, document_citations, chunks = knowledge_service.search_context(db, query)
        if chunks:
            context = _format_internal_context(chunks, start_index)
            contexts.append("### دانش داخلی سازمان\n" + context)
        citations.extend(
            {
                **citation,
                "reference": start_index + index - 1,
                "source_type": "internal_knowledge",
            }
            for index, citation in enumerate(document_citations, start=1)
        )
    except SQLAlchemyError as exc:
        logger.warning("Internal knowledge search unavailable (%s)", type(exc).__name__)
        status = "unavailable"

    if user is not None:
        try:
            record = _process_record_context(db, query, user)
        except (SQLAlchemyError, Conflict, NotFound) as exc:
            logger.warning("Structured process search unavailable (%s)", type(exc).__name__)
            status = "unavailable"
            record = None
        if record:
            content, citation = record
            reference = start_index + len(citations)
            contexts.append(
                f"### اطلاعات ساختاریافته از فرایندهای مجاز\n[{reference}] "
                f"({citation['title']})\n{content}"
            )
            citations.append({**citation, "reference": reference})

    return "\n\n".join(contexts), citations, status


def retrieve_sources(
    db: Session | None, query: str, *, user: User | None = None
) -> SearchBundle:
    """Prioritize internal data, then use web results on explicit demand or a coverage gap."""
    if db is None:
        return SearchBundle(internal_status="unavailable")

    internal_context, citations, internal_status = search_internal(db, query, user=user)
    should_search_web = web_search.requires_web(query) or not citations
    web_status = "not_requested"
    contexts = [internal_context] if internal_context else []

    if should_search_web:
        if not web_search.enabled():
            web_status = "disabled"
        else:
            activity.record("web")
            results, web_status = web_search.search_with_status(query)
            web_context, web_citations = web_search.format_context(
                results, start_index=len(citations) + 1
            )
            if web_context:
                contexts.append(
                    "### اطلاعات عمومی از وب (منبع رسمی سازمان نیست)\n" + web_context
                )
                citations.extend(web_citations)

    return SearchBundle(
        context="\n\n".join(contexts),
        citations=citations,
        internal_status=internal_status,
        web_status=web_status,
    )


__all__ = ["SearchBundle", "retrieve_sources", "search_internal"]

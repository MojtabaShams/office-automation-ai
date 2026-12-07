import pytest

from app.knowledge import RetrievedChunk
from app.services import knowledge_service


def _chunk(title: str, content: str, score: float = 0.02) -> RetrievedChunk:
    return RetrievedChunk(
        id="chunk-1",
        title=title,
        source="knowledge.md",
        content=content,
        score=score,
        chunk_index=0,
    )


def test_leave_law_query_keeps_relevant_chunk() -> None:
    chunk = _chunk("مرخصی کارکنان", "قانون مرخصی استحقاقی و شرایط استفاده از آن")
    assert knowledge_service._chunk_matches_query("قانون مرخصی چیست؟", chunk)


def test_unrelated_or_generic_chunk_fails_relevance_gate() -> None:
    chunk = _chunk("مرخصی کارکنان", "قانون مرخصی استحقاقی و شرایط استفاده از آن")
    assert not knowledge_service._chunk_matches_query("ساعت چنده", chunk)
    assert not knowledge_service._chunk_matches_query("قانون چیست", chunk)


def test_search_context_returns_citations_only_for_relevant_chunks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    relevant = _chunk("مرخصی کارکنان", "قانون مرخصی استحقاقی و شرایط استفاده از آن")
    unrelated = _chunk("هواشناسی", "پیش‌بینی وضعیت آب‌وهوا")

    def fake_search(db: object, query: str) -> list[RetrievedChunk]:
        assert db is not None
        assert query == "قانون مرخصی چیست؟"
        return [relevant, unrelated]

    monkeypatch.setattr(
        knowledge_service,
        "search",
        fake_search,
    )

    context, citations, chunks = knowledge_service.search_context(
        object(), "قانون مرخصی چیست؟"
    )

    assert "مرخصی استحقاقی" in context
    assert "هواشناسی" not in context
    assert citations == [relevant.as_citation()]
    assert chunks == [relevant]

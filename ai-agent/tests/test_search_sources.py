from types import SimpleNamespace

import httpx

from app.agents import search_sources, tools, web_search
from app.core.config import settings


def _citation(reference: int = 1) -> dict:
    return {
        "reference": reference,
        "source_type": "internal_knowledge",
        "title": "راهنمای داخلی",
        "source": "guide.md",
    }


def test_internal_coverage_does_not_trigger_web_search(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        search_sources,
        "search_internal",
        lambda *_args, **_kwargs: ("### دانش داخلی\n[1] راهنمای مرخصی", [_citation()], "ok"),
    )
    monkeypatch.setattr(web_search, "enabled", lambda: True)
    monkeypatch.setattr(web_search, "requires_web", lambda _query: False)
    monkeypatch.setattr(
        web_search,
        "search_with_status",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("unexpected web call")),
    )

    result = search_sources.retrieve_sources(object(), "شرایط مرخصی چیست؟")

    assert "دانش داخلی" in result.context
    assert result.citations == [_citation()]
    assert result.web_status == "not_requested"


def test_missing_internal_coverage_falls_back_to_web_with_linked_citation(
    monkeypatch,
) -> None:
    monkeypatch.setattr(search_sources, "search_internal", lambda *_args, **_kwargs: ("", [], "ok"))
    monkeypatch.setattr(web_search, "enabled", lambda: True)
    monkeypatch.setattr(web_search, "requires_web", lambda _query: False)
    monkeypatch.setattr(
        web_search,
        "search_with_status",
        lambda query: (
            [{"title": "منبع عمومی", "url": "https://example.org/rule", "snippet": "خلاصه"}],
            "ok",
        ),
    )

    result = search_sources.retrieve_sources(object(), "شرایط عمومی یک خدمت چیست؟")

    assert "اطلاعات عمومی از وب" in result.context
    assert "[1]" in result.context
    assert result.citations[0]["source_type"] == "web"
    assert result.citations[0]["url"] == "https://example.org/rule"
    assert result.web_status == "ok"


def test_explicit_freshness_query_combines_internal_and_web_sources(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        search_sources,
        "search_internal",
        lambda *_args, **_kwargs: ("### دانش داخلی\n[1] قانون داخلی", [_citation()], "ok"),
    )
    monkeypatch.setattr(web_search, "enabled", lambda: True)
    monkeypatch.setattr(web_search, "requires_web", lambda _query: True)
    monkeypatch.setattr(
        web_search,
        "search_with_status",
        lambda _query: (
            [{"title": "قانون به‌روز", "url": "https://example.org/latest", "snippet": "اطلاعات جدید"}],
            "ok",
        ),
    )

    result = search_sources.retrieve_sources(object(), "آخرین تغییرات قانون مرخصی")

    assert "[1]" in result.context
    assert "[2]" in result.context
    assert [citation["reference"] for citation in result.citations] == [1, 2]
    assert [citation["source_type"] for citation in result.citations] == [
        "internal_knowledge",
        "web",
    ]


def test_process_records_are_skipped_for_anonymous_search(monkeypatch) -> None:
    def fail_if_searched(*_args, **_kwargs):
        raise AssertionError("anonymous search must not inspect process records")

    monkeypatch.setattr(search_sources.guidance, "match_process", fail_if_searched)

    assert search_sources._process_record_context(object(), "فرایند مرخصی", None) is None


def test_web_query_strips_common_account_identifiers() -> None:
    query = web_search.prepare_query(
        "شرایط مرخصی برای user@example.com و 09123456789 با کد ۱۲۳۴۵۶۷۸۹۰"
    )

    assert "user@example.com" not in query
    assert "09123456789" not in query
    assert "1234567890" not in query
    assert "شرایط مرخصی" in query


def test_web_timeout_is_bounded_and_reported_without_breaking_search(
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "WEB_SEARCH_ENABLED", True)
    monkeypatch.setattr(settings, "TAVILY_API_KEY", "")
    monkeypatch.setattr(settings, "WEB_SEARCH_TIMEOUT_SECONDS", 0.25)
    monkeypatch.setattr(settings, "WEB_SEARCH_MAX_RESULTS", 4)
    requests = []

    def timeout(url, **kwargs):
        requests.append((url, kwargs))
        raise httpx.TimeoutException("simulated timeout")

    monkeypatch.setattr(web_search.httpx, "post", timeout)
    results, status = web_search.search_with_status("قانون مرخصی اداری")

    assert results == []
    assert status == "unavailable"
    assert requests[0][1]["timeout"] == 0.25


def test_published_process_context_uses_role_filtered_summary(monkeypatch) -> None:
    user = object()
    row = SimpleNamespace(
        id="process-leave",
        code="leave",
        title="مرخصی",
        published_json={"stages": [{"id": "applicant"}]},
    )
    stepper = {"steps": [{"id": "applicant", "canAct": True}]}
    filtered = {"summaryText": "خلاصه مجاز مرحله متقاضی"}

    monkeypatch.setattr(
        search_sources.guidance,
        "match_process",
        lambda _db, _query, supplied_user: "process-leave" if supplied_user is user else None,
    )
    monkeypatch.setattr(search_sources.process_service, "get_definition", lambda *_args: row)
    monkeypatch.setattr(
        search_sources.process_access_service,
        "can_view_process",
        lambda _user, _snapshot: True,
    )
    monkeypatch.setattr(
        search_sources.process_flow_service,
        "stepper_payload",
        lambda *_args, **_kwargs: stepper,
    )
    monkeypatch.setattr(
        search_sources.consultation_service,
        "consultation_summary",
        lambda *_args: {"summaryText": "raw summary"},
    )

    def filter_summary(summary, supplied_stepper, supplied_user):
        assert supplied_stepper is stepper
        assert supplied_user is user
        return filtered

    monkeypatch.setattr(
        search_sources.process_access_service,
        "filter_consultation_summary",
        filter_summary,
    )

    result = search_sources._process_record_context(object(), "فرایند مرخصی", user)

    assert result is not None
    content, citation = result
    assert content == "خلاصه مجاز مرحله متقاضی"
    assert citation["source_type"] == "internal_record"
    assert citation["record_id"] == "process-leave"


def test_search_tools_append_citations_after_preloaded_sources(monkeypatch) -> None:
    monkeypatch.setattr(
        tools,
        "search_internal",
        lambda *_args, **kwargs: (
            f"[{kwargs['start_index']}] نتیجه داخلی",
            [
                {
                    "reference": kwargs["start_index"],
                    "source_type": "internal_knowledge",
                    "title": "راهنمای تکمیلی",
                    "source": "extra.md",
                }
            ],
            "ok",
        ),
    )
    tools.set_context(db=object(), user_id=None, citations=[_citation()])

    output = tools.search_knowledge.invoke({"query": "اطلاعات تکمیلی"})

    assert "[2] نتیجه داخلی" in output
    assert tools.collected_tool_citations()[0]["reference"] == 2


def test_search_web_tool_exposes_numbered_citation_and_url(monkeypatch) -> None:
    monkeypatch.setattr(web_search, "enabled", lambda: True)
    monkeypatch.setattr(
        web_search,
        "search_with_status",
        lambda _query: (
            [{"title": "منبع", "url": "https://example.org/rule", "snippet": "خلاصه"}],
            "ok",
        ),
    )
    tools.set_context(db=object(), user_id=None, citations=[_citation()])

    output = tools.search_web.invoke({"query": "آخرین قانون"})

    assert "[2]" in output
    assert "https://example.org/rule" in output
    assert tools.collected_tool_citations()[0]["reference"] == 2

import pytest

from app.agents.scope import is_administrative_query, is_out_of_scope
from app.agents import runner


def test_common_non_service_topics_are_out_of_scope() -> None:
    assert is_out_of_scope("ساعت چنده", "general")
    assert is_out_of_scope("هوا چطوره", "general")
    assert is_out_of_scope("یه جوک بگو", "general")
    assert is_out_of_scope("یک برنامه پایتون بنویس", "general")


def test_administrative_questions_remain_in_scope() -> None:
    assert not is_out_of_scope("قانون مرخصی چیست؟", "knowledge")
    assert not is_out_of_scope("ساعت کاری اداره چیست؟", "general")
    assert not is_out_of_scope("ماموریت", "mission_request")
    assert is_administrative_query("شرایط مرخصی کارکنان")


def test_anonymous_greeting_and_time_question_skip_retrieval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_if_retrieved(*_args, **_kwargs):
        raise AssertionError("out-of-scope turns must not retrieve knowledge")

    monkeypatch.setattr(runner.knowledge_service, "search_context", fail_if_retrieved)

    greeting, greeting_citations = runner.answer_anonymous(None, "سلام")
    time_answer, time_citations = runner.answer_anonymous(None, "ساعت چنده")

    assert greeting.startswith("سلام، وقتتون بخیر.")
    assert "خارج از حوزه خدمات اداری" in time_answer
    assert greeting_citations == time_citations == []

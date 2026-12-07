"""Tests for intent recognition and form pre-filling helpers."""

import pytest
from types import SimpleNamespace

from app.services import intent_service


def test_detect_intent_and_entities() -> None:
    text = "می‌خوام از ۲ آبان تا ۱۰ آبان مرخصی بگیرم"
    assert intent_service.detect_intent(text) == "leave_request"
    entities = intent_service.extract_entities(text)
    assert "leave_type" not in entities
    assert entities["start_date"].endswith("/08/02")
    assert entities["end_date"].endswith("/08/10")
    assert entities["duration_days"] == 9


def test_shared_month_and_duration() -> None:
    entities = intent_service.extract_entities("می‌خواهم از ۱۰ تا ۲۰ آذر مرخصی بگیرم")
    assert entities["start_date"].endswith("/09/10")
    assert entities["end_date"].endswith("/09/20")
    assert entities["duration_days"] == 11


def test_shared_month_and_duration_without_from_marker() -> None:
    entities = intent_service.extract_entities("من ۱۰ تا ۲۰ آذر مرخصی می‌خواهم")
    assert entities["start_date"].endswith("/09/10")
    assert entities["end_date"].endswith("/09/20")
    assert entities["duration_days"] == 11


def test_english_transliterated_jalali_range_and_numeric_digits() -> None:
    entities = intent_service.extract_entities("From 10 Azar to 20 Azar")
    assert entities["start_date"].endswith("/09/10")
    assert entities["end_date"].endswith("/09/20")
    assert entities["duration_days"] == 11

    explicit = intent_service.extract_entities("از ۱۰ آذر ۱۴۰۳ تا ۲۰ آذر ۱۴۰۳")
    assert explicit["start_date"] == "1403/09/10"
    assert explicit["end_date"] == "1403/09/20"
    assert explicit["duration_days"] == 11


def test_english_gregorian_dates_and_explicit_leave_type() -> None:
    entities = intent_service.extract_entities(
        "I need sick leave from December 20 to December 30, 2026"
    )
    assert entities["start_date"] == "1405/09/29"
    assert entities["end_date"] == "1405/10/09"
    assert entities["duration_days"] == 11
    assert entities["leave_type"] == "استعلاجی"

    numeric = intent_service.extract_entities(
        "Annual leave from 20/12/2026 through 30/12/2026"
    )
    assert numeric["start_date"] == entities["start_date"]
    assert numeric["end_date"] == entities["end_date"]
    assert numeric["leave_type"] == "استحقاقی"

    us_numeric = intent_service.extract_entities(
        "Annual leave from 12/20/2026 to 12/30/2026"
    )
    assert us_numeric["start_date"] == entities["start_date"]
    assert us_numeric["end_date"] == entities["end_date"]

    abbreviated = intent_service.extract_entities(
        "Leave from Dec. 20 to Dec. 30, 2026"
    )
    assert abbreviated["start_date"] == entities["start_date"]
    assert abbreviated["end_date"] == entities["end_date"]


def test_leave_duration_is_retained_and_cross_new_year_dates_are_inclusive() -> None:
    incomplete = intent_service.extract_entities("I want 10 days of leave")
    assert incomplete["duration_days"] == 10
    assert "start_date" not in incomplete

    across_new_year = intent_service.extract_entities(
        "از ۲۹ اسفند ۱۴۰۳ تا ۵ فروردین ۱۴۰۴"
    )
    assert across_new_year["start_date"] == "1403/12/29"
    assert across_new_year["end_date"] == "1404/01/05"
    assert across_new_year["duration_days"] == 7


def test_broad_auth_phrases() -> None:
    assert intent_service.detect_intent("چطوری باید وارد حسابم شوم؟") == "auth_login"
    assert intent_service.detect_intent("می‌خواهم وارد حسابم شوم") == "auth_login"
    assert intent_service.detect_intent("چطور لاگین کنم") == "auth_login"
    assert intent_service.detect_intent("حساب ندارم") == "auth_register"
    assert intent_service.detect_intent("ثبت نام می‌خواهم") == "auth_register"
    assert intent_service.needs_auth("چطوری باید وارد حسابم شوم؟") is True
    assert intent_service.detect_intent("پروانه ساختمانی می‌خواهم") == "construction_permit"
    assert intent_service.detect_intent("ورود به حساب") == "auth_login"
    assert intent_service.detect_intent("ثبت نام کاربر جدید") == "auth_register"
    assert intent_service.needs_auth("ثبت نام کاربر جدید") is True


def test_leave_and_mission_have_distinct_intents() -> None:
    assert intent_service.detect_intent("می‌خواهم مرخصی بگیرم") == "leave_request"
    assert intent_service.detect_intent("برای ماموریت اقدام کنم") == "mission_request"
    assert intent_service.detect_intent("ماموریت") == "mission_request"
    assert intent_service.detect_intent("قانون مرخصی چیست؟") == "knowledge"
    assert intent_service.detect_intent("شرایط ماموریت چیست؟") == "knowledge"


def test_process_resolution_never_substitutes_an_unrelated_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services import chat_service, process_service

    processes = [
        {"id": "process-payroll", "title": "پرداخت حقوق", "code": "payroll"},
        {"id": "process-mission", "title": "درخواست ماموریت", "code": "mission"},
    ]

    def fake_list_definitions(
        _db: object, *, status: str, published_only: bool
    ) -> list[dict[str, str]]:
        assert _db is not None
        assert status == "active" and published_only
        return processes

    monkeypatch.setattr(process_service, "list_definitions", fake_list_definitions)

    assert chat_service._resolve_process_id(object(), ("mission", "ماموریت")) == "process-mission"
    assert chat_service._resolve_process_id(object(), ("leave", "مرخصی")) is None


def test_mission_chat_opens_its_own_process_and_form(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import chat_service, process_service

    user = SimpleNamespace(id="user-1", role="employee", role_id="role-employee")
    session = SimpleNamespace(id="session-1")
    def fake_resolve_session(
        _db: object,
        _user: object,
        *,
        session_id: str | None,
        new_session: bool,
    ) -> SimpleNamespace:
        assert _db is not None and _user is user
        assert session_id is None and new_session
        return session

    def fake_pending_slots(_db: object, current_session: object) -> None:
        assert _db is not None
        assert current_session is session
        return None

    def fake_published_processes(_db: object, current_user: object) -> list[dict[str, str]]:
        assert _db is not None
        assert current_user is user
        return [
            {
                "id": "process-mission",
                "title": "ماموریت",
                "code": "mission",
                "stages": [
                    {
                        "id": "mission-intake",
                        "assignee": {"kind": "role", "accessLevelId": "role-employee"},
                    }
                ],
            }
        ]

    def fake_extract_entities(text: str) -> dict:
        assert text == "ماموریت"
        return {}

    def fake_user_profile(_db: object, user_id: str) -> dict:
        assert _db is not None
        assert user_id == user.id
        return {}

    def fake_stepper_payload(
        _db: object, process_id: str, *, prefill: dict, user: object
    ) -> dict:
        assert _db is not None
        assert user is not None
        return {
            "process_id": process_id,
            "prefill": prefill,
            "steps": [
                {
                    "id": "mission-intake",
                    "assignee": {"kind": "role", "accessLevelId": "role-employee"},
                    "forms": [],
                    "collectsInput": True,
                }
            ],
        }

    def fake_add_message(*args: object, **kwargs: object) -> None:
        assert args and kwargs.get("role") in {"user", "assistant"}

    monkeypatch.setattr(chat_service, "_resolve_session", fake_resolve_session)
    monkeypatch.setattr(chat_service, "_pending_leave_slots", fake_pending_slots)
    monkeypatch.setattr(
        chat_service.process_flow_service,
        "published_processes",
        fake_published_processes,
    )
    monkeypatch.setattr(
        chat_service.intent_service, "extract_entities", fake_extract_entities
    )
    monkeypatch.setattr(chat_service.intent_service, "get_user_profile", fake_user_profile)
    monkeypatch.setattr(
        chat_service.form_prefill_service,
        "conversation_history",
        lambda *_args, **_kwargs: [{"role": "user", "content": "ماموریت"}],
    )
    monkeypatch.setattr(
        chat_service.process_flow_service,
        "stepper_payload",
        fake_stepper_payload,
    )
    monkeypatch.setattr(chat_service.session_repo, "add_message", fake_add_message)

    def fake_public_user(_user: object) -> dict[str, str]:
        assert _user is user
        return {"id": "user-1"}

    monkeypatch.setattr(chat_service, "public_user", fake_public_user)

    result = chat_service.handle_chat(
        object(), user=user, message="ماموریت", new_session=True
    )

    assert result.intent == "mission_request"
    assert result.stepper["process_id"] == "process-mission"
    assert result.action["form_id"] == "mission_request"


def test_construction_intent() -> None:
    assert intent_service.detect_intent("پروانه ساختمانی می‌خواهم") == "construction_permit"
    entities = {"start_date": "Nov 2", "end_date": "Nov 10", "leave_type": "مرخصی"}
    user_ctx = {"applicant_name": "سارا", "department": "اداری"}
    prefill = intent_service.build_prefill("leave_request", entities, user_ctx)
    fields = [
        {"name": "applicant_name", "type": "text"},
        {"name": "start_date", "type": "date"},
        {"name": "end_date", "type": "date"},
        {"name": "leave_type", "type": "select"},
    ]
    mapped = intent_service.map_prefill_to_fields(fields, prefill)
def test_prefill_mapping() -> None:
    entities = {"start_date": "Nov 2", "end_date": "Nov 10", "leave_type": "مرخصی"}
    user_ctx = {"applicant_name": "سارا", "department": "اداری"}
    prefill = intent_service.build_prefill("leave_request", entities, user_ctx)
    fields = [
        {"name": "applicant_name", "type": "text"},
        {"name": "start_date", "type": "date"},
        {"name": "end_date", "type": "date"},
        {"name": "leave_type", "type": "select"},
    ]
    mapped = intent_service.map_prefill_to_fields(fields, prefill)
    assert mapped["applicant_name"] == "سارا"
    assert mapped["start_date"] == "Nov 2"
    assert mapped["end_date"] == "Nov 10"
    assert mapped["leave_type"] == "مرخصی"
    assert mapped["applicant_name"] == "سارا"
    assert mapped["start_date"] == "Nov 2"
    assert mapped["end_date"] == "Nov 10"
    assert mapped["leave_type"] == "مرخصی"
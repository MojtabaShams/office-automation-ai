from __future__ import annotations

from types import SimpleNamespace

from app.services import form_prefill_service


def test_complaint_form_uses_approved_draft_and_profile_values() -> None:
    form = {
        "form_id": "complaint",
        "title": "فرم ثبت شکایت",
        "fields": [
            {"name": "full_name", "label": "نام و نام خانوادگی", "type": "text"},
            {"name": "mobile", "label": "شماره تماس", "type": "tel"},
            {"name": "subject", "label": "موضوع", "type": "text"},
            {"name": "description", "label": "شرح", "type": "textarea"},
        ],
    }
    history = [
        {
            "role": "user",
            "content": "I want to complain about the broken elevator in the east building.",
        },
        {
            "role": "assistant",
            "content": "متن پیشنهادی: آسانسور ساختمان شرقی از روز دوشنبه خراب است.",
        },
        {"role": "user", "content": "Send this."},
    ]

    result = form_prefill_service.prefill_form(
        form,
        history,
        user_context={"full_name": "سارا محمدی", "mobile": "09120000000"},
    )

    assert result["prefill"] == {
        "full_name": "سارا محمدی",
        "mobile": "09120000000",
        "description": "آسانسور ساختمان شرقی از روز دوشنبه خراب است.",
    }


def test_stepper_maps_dates_numbers_and_labeled_fields_across_forms() -> None:
    stepper = {
        "steps": [
            {
                "forms": [
                    {
                        "form_id": "mission_request",
                        "fields": [
                            {"id": "destination", "label": "مقصد مأموریت", "type": "text"},
                            {"id": "date", "label": "تاریخ", "type": "date"},
                            {"id": "hours", "label": "تعداد ساعت", "type": "number"},
                            {"id": "purpose", "label": "هدف مأموریت", "type": "textarea"},
                        ],
                    }
                ]
            }
        ]
    }
    history = [
        {"role": "user", "content": "مقصد مأموریت: شیراز"},
        {
            "role": "user",
            "content": "I need 2.5 hours on December 20, 2026 for inventory review.",
        },
        {"role": "user", "content": "هدف مأموریت: بررسی موجودی انبار"},
    ]

    result = form_prefill_service.prefill_stepper(stepper, history)
    prefill = result["steps"][0]["forms"][0]["prefill"]

    assert prefill["destination"] == "شیراز"
    assert prefill["date"] == "1405/09/29"
    assert prefill["hours"] == 2.5
    assert prefill["purpose"] == "بررسی موجودی انبار"


def test_form_preserves_supplied_custom_field_values_and_validates_options() -> None:
    form = {
        "form_id": "custom-request",
        "fields": [
            {"id": "case_reference", "label": "شماره پرونده", "type": "text"},
            {
                "id": "request_kind",
                "label": "نوع درخواست",
                "type": "select",
                "options": ["شکایت", "پیشنهاد"],
            },
        ],
        "prefill": {
            "case_reference": "CASE-17",
            "request_kind": "پیشنهاد",
            "unknown_field": "ignored",
        },
    }

    result = form_prefill_service.prefill_form(form, [])

    assert result["prefill"] == {
        "case_reference": "CASE-17",
        "request_kind": "پیشنهاد",
    }


def test_natural_language_date_values_are_normalized_for_date_fields() -> None:
    form = {
        "form_id": "overtime_request",
        "fields": [
            {"name": "date", "label": "تاریخ", "type": "date"},
            {"name": "hours", "label": "تعداد ساعت", "type": "number"},
        ],
    }

    result = form_prefill_service.prefill_form(
        form,
        [{"role": "user", "content": "تاریخ: ۲۰ آذر"}],
    )

    assert result["prefill"]["date"].endswith("/09/20")


def test_conversation_history_reads_all_persisted_messages_and_appends_current(
    monkeypatch,
) -> None:
    from app.repositories import session_repo

    stored = [
        SimpleNamespace(role="user", content="Earlier request details"),
        SimpleNamespace(role="assistant", content="Follow-up question"),
    ]
    monkeypatch.setattr(session_repo, "load_messages", lambda _db, _id: stored)

    history = form_prefill_service.conversation_history(
        object(),
        "session-1",
        fallback=[{"role": "user", "content": "Truncated model history"}],
        current_message="Send this.",
    )

    assert [message["content"] for message in history] == [
        "Earlier request details",
        "Follow-up question",
        "Send this.",
    ]


def test_agent_runner_prefills_every_opened_form_from_full_history(monkeypatch) -> None:
    from app.agents import runner

    history = [
        {"role": "user", "content": "I want to report the broken elevator."},
        {"role": "assistant", "content": "متن پیشنهادی: آسانسور ساختمان خراب است."},
        {"role": "user", "content": "Send this."},
    ]
    form = {
        "form_id": "complaint",
        "title": "ثبت شکایت",
        "fields": [{"name": "description", "label": "شرح", "type": "textarea"}],
    }

    class FakeGraph:
        def invoke(self, _state, *, config):
            assert config["configurable"]["db"] is db
            return {"messages": [], "reply": "فرم باز شد", "form_payload": form}

    db = object()
    monkeypatch.setattr(runner, "build_graph", lambda: FakeGraph())
    monkeypatch.setattr(runner, "get_llm", lambda: None)
    monkeypatch.setattr(
        runner.form_prefill_service,
        "conversation_history",
        lambda *_args, **_kwargs: history,
    )
    monkeypatch.setattr(
        runner.intent_service,
        "get_user_profile",
        lambda *_args: {"full_name": "سارا محمدی"},
    )

    result = runner.run_agent(
        db=db,
        user_id="user-1",
        session_id="session-1",
        history=[],
        summary=None,
        message="Send this.",
        pending_form_id=None,
    )

    assert result.form["prefill"] == {
        "description": "آسانسور ساختمان خراب است.",
    }


def test_form_guidance_exposes_field_ids_for_prefill_tool_arguments(monkeypatch) -> None:
    from app.agents import guidance
    from app.services import form_service

    definition = SimpleNamespace(
        id="complaint",
        title="فرم شکایت",
        description="",
        requirements=[],
        fields=[
            {"name": "description", "label": "شرح", "type": "textarea", "required": True}
        ],
    )
    monkeypatch.setattr(form_service, "get_definition", lambda *_args: definition)
    requirements = form_service.get_requirements_text(None, "complaint")
    assert "description | شرح" in requirements

    process_text = guidance._forms_text(
        {
            "title": "ثبت شکایت",
            "steps": [
                {
                    "collectsInput": True,
                    "index": 1,
                    "title": "ثبت درخواست",
                    "forms": [
                        {
                            "title": "فرم شکایت",
                            "fields": [
                                {"id": "complaint_body", "label": "شرح", "type": "textarea"}
                            ],
                        }
                    ],
                }
            ],
        }
    )
    assert "complaint_body | شرح" in process_text

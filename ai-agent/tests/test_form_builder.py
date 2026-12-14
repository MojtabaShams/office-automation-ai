"""Tests for the Form Builder Agent: schema validation, condition evaluation,
formula evaluation, and the agent producing valid JSON from a simple description.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from langchain_core.messages import AIMessage

from app.core.exceptions import ValidationError
from app.services import form_service
from app.services.formula import FormulaError, evaluate_formula

from app.form_builder.agent import build_form_from_description
from app.form_builder import tools as fb_tools


# ---------------------------------------------------------------------------
# Schema validation
# ---------------------------------------------------------------------------

VALID_FORM = {
    "id": "leave_request",
    "title": "فرم درخواست مرخصی",
    "description": "ثبت درخواست مرخصی",
    "category": "منابع انسانی",
    "submitLabel": "ثبت درخواست",
    "fields": [
        {
            "name": "employee_name",
            "label": "نام و نام خانوادگی",
            "type": "text",
            "required": True,
            "helpText": "نام و نام خانوادگی را وارد کنید.",
        },
        {
            "name": "days",
            "label": "تعداد روز",
            "type": "number",
            "required": True,
            "minValue": 1,
            "maxValue": 365,
        },
        {
            "name": "leave_type",
            "label": "نوع مرخصی",
            "type": "select",
            "required": True,
            "options": ["استحقاقی", "استعلاجی"],
        },
    ],
}


def test_validate_form_json_accepts_valid_form() -> None:
    result = form_service.validate_form_json(VALID_FORM)
    assert result["errors"] == []
    assert isinstance(result["warnings"], list)


def test_validate_form_json_rejects_bad_id() -> None:
    payload = {**VALID_FORM, "id": "Invalid Id"}
    result = form_service.validate_form_json(payload)
    assert any("شناسه" in e for e in result["errors"])


def test_validate_form_json_rejects_missing_title() -> None:
    payload = {**VALID_FORM}
    del payload["title"]
    result = form_service.validate_form_json(payload)
    assert any("عنوان" in e for e in result["errors"])


def test_validate_form_json_rejects_empty_fields() -> None:
    payload = {**VALID_FORM, "fields": []}
    result = form_service.validate_form_json(payload)
    assert any("فیلد" in e for e in result["errors"])


def test_validate_form_json_rejects_unsupported_type() -> None:
    payload = {**VALID_FORM, "fields": [{"name": "f", "label": "F", "type": "mystery"}]}
    result = form_service.validate_form_json(payload)
    assert any("پشتیبانی" in e for e in result["errors"])


def test_validate_form_json_rejects_select_without_options() -> None:
    payload = {**VALID_FORM, "fields": [{"name": "f", "label": "F", "type": "select"}]}
    result = form_service.validate_form_json(payload)
    assert any("گزینه" in e for e in result["errors"])


def test_validate_form_json_never_raises_on_malformed_input() -> None:
    for bad in (None, "not a dict", 42, ["list"]):
        result = form_service.validate_form_json(bad)  # type: ignore[arg-type]
        assert isinstance(result, dict)
        assert "errors" in result


def test_validate_form_json_nested_group_without_subfields_warns() -> None:
    payload = {
        **VALID_FORM,
        "fields": [
            {"name": "section", "label": "بخش", "type": "section"},
        ],
    }
    result = form_service.validate_form_json(payload)
    assert any("زیرفیلد" in w for w in result["warnings"])


# ---------------------------------------------------------------------------
# Condition evaluation
# ---------------------------------------------------------------------------

def test_condition_and_logic() -> None:
    cond = {
        "logic": "and",
        "clauses": [
            {"variableId": "age", "operator": "greaterThan", "value": "18"},
            {"variableId": "agree", "operator": "equals", "value": "yes"},
        ],
    }
    assert form_service._eval_condition(cond, {"age": "25", "agree": "yes"}) is True
    assert form_service._eval_condition(cond, {"age": "10", "agree": "yes"}) is False
    assert form_service._eval_condition(cond, {"age": "25", "agree": "no"}) is False


def test_condition_or_logic() -> None:
    cond = {
        "logic": "or",
        "clauses": [
            {"variableId": "a", "operator": "equals", "value": "1"},
            {"variableId": "b", "operator": "equals", "value": "2"},
        ],
    }
    assert form_service._eval_condition(cond, {"a": "1", "b": "9"}) is True
    assert form_service._eval_condition(cond, {"a": "9", "b": "2"}) is True
    assert form_service._eval_condition(cond, {"a": "9", "b": "9"}) is False


def test_condition_operators() -> None:
    cases = [
        (
            {"logic": "and", "clauses": [{"variableId": "x", "operator": "equals", "value": "5"}]},
            {"x": "5"}, True),
        (
            {"logic": "and", "clauses": [{"variableId": "x", "operator": "notEquals", "value": "5"}]},
            {"x": "5"}, False),
        (
            {"logic": "and", "clauses": [{"variableId": "x", "operator": "greaterThan", "value": "5"}]},
            {"x": "10"}, True),
        (
            {"logic": "and", "clauses": [{"variableId": "x", "operator": "lessThan", "value": "5"}]},
            {"x": "10"}, False),
        (
            {"logic": "and", "clauses": [{"variableId": "x", "operator": "contains", "value": "sale"}]},
            {"x": "onsale"}, True),
        (
            {"logic": "and", "clauses": [{"variableId": "x", "operator": "isEmpty", "value": ""}]},
            {"x": ""}, True),
        (
            {"logic": "and", "clauses": [{"variableId": "x", "operator": "isNotEmpty", "value": ""}]},
            {"x": "hi"}, True),
    ]
    for cond, values, expected in cases:
        assert form_service._eval_condition(cond, values) is expected, cond


def test_condition_missing_variable_is_empty() -> None:
    cond = {"variableId": "missing", "operator": "isEmpty", "value": ""}
    assert form_service._eval_condition(cond, {}) is True


# ---------------------------------------------------------------------------
# Formula evaluation
# ---------------------------------------------------------------------------

def _formula(tokens: list[dict]) -> dict:
    return {"tokens": tokens}


def test_formula_simple_arithmetic() -> None:
    assert evaluate_formula(
        _formula([{"kind": "number", "value": "2"}, {"kind": "operator", "value": "+"},
                  {"kind": "number", "value": "3"}]),
        {},
    ) == 5.0


def test_formula_variables() -> None:
    assert evaluate_formula(
        _formula([{"kind": "variable", "variableId": "days"}, {"kind": "operator", "value": "*"},
                  {"kind": "number", "value": "10"}]),
        {"days": 4},
    ) == 40.0


def test_formula_unknown_variable_is_zero() -> None:
    assert evaluate_formula(
        _formula([{"kind": "variable", "variableId": "absent"}, {"kind": "operator", "value": "+"},
                  {"kind": "number", "value": "7"}]),
        {},
    ) == 7.0


def test_formula_functions() -> None:
    assert evaluate_formula(
        _formula([{"kind": "function", "value": "round"}, {"kind": "operator", "value": "("},
                  {"kind": "number", "value": "2.7"}, {"kind": "operator", "value": ")"}]),
        {},
    ) == 3.0
    assert evaluate_formula(
        _formula([{"kind": "function", "value": "max"}, {"kind": "operator", "value": "("},
                  {"kind": "number", "value": "3"}, {"kind": "operator", "value": ","},
                  {"kind": "number", "value": "9"}, {"kind": "operator", "value": ")"}]),
        {},
    ) == 9.0
    assert evaluate_formula(
        _formula([{"kind": "function", "value": "pow"}, {"kind": "operator", "value": "("},
                  {"kind": "number", "value": "2"}, {"kind": "operator", "value": ","},
                  {"kind": "number", "value": "3"}, {"kind": "operator", "value": ")"}]),
        {},
    ) == 8.0


def test_formula_division_by_zero_is_zero() -> None:
    assert evaluate_formula(
        _formula([{"kind": "number", "value": "5"}, {"kind": "operator", "value": "/"},
                  {"kind": "number", "value": "0"}]),
        {},
    ) == 0.0


def test_formula_malformed_raises() -> None:
    with pytest.raises(FormulaError):
        evaluate_formula(_formula([{"kind": "function", "value": "unknown_fn"},
                                   {"kind": "number", "value": "1"}]), {})


# ---------------------------------------------------------------------------
# Form Builder Agent produces valid JSON
# ---------------------------------------------------------------------------

class FakeModel:
    """Fake chat model returning a JSON form definition."""

    def __init__(self, content: str) -> None:
        self.content = content

    def invoke(self, messages: list[Any]) -> AIMessage:
        return AIMessage(content=self.content)


def _install_fake_llm(monkeypatch: pytest.MonkeyPatch, content: str) -> None:
    fake = FakeModel(content)
    monkeypatch.setattr("app.form_builder.agent.get_chat_model", lambda *a, **k: None)
    monkeypatch.setattr("app.form_builder.agent.get_llm", lambda: fake)


def _db_session():
    from app.core.database import SessionLocal
    return SessionLocal()


def test_agent_produces_valid_json_from_description(monkeypatch: pytest.MonkeyPatch) -> None:
    form_json = json.dumps({
        "id": "leave_request",
        "title": "فرم درخواست مرخصی",
        "fields": [
            {"name": "employee_name", "label": "نام و نام خانوادگی", "type": "text", "required": True},
            {"name": "days", "label": "تعداد روز", "type": "number", "required": True},
        ],
    }, ensure_ascii=False)
    _install_fake_llm(monkeypatch, form_json)

    db = _db_session()
    try:
        result = build_form_from_description(
            description="فرم درخواست مرخصی با فیلد نام و تعداد روز",
            db=db,
        )
    finally:
        db.close()

    assert result["clarifying_questions"] == []
    assert result["form_json"] != {}
    assert result["form_json"]["id"] == "leave_request"
    assert result["form_json"]["title"] == "فرم درخواست مرخصی"
    assert len(result["form_json"]["fields"]) == 2
    assert result["validation"]["errors"] == []
    assert isinstance(result["raw_response"], str)


def test_agent_asks_clarifying_when_ambiguous(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake_llm(monkeypatch, "{}")

    db = _db_session()
    try:
        result = build_form_from_description(description="", db=db)
    finally:
        db.close()

    assert result["form_json"] == {}
    assert len(result["clarifying_questions"]) >= 1


def test_tools_return_expected_shapes() -> None:
    schema = fb_tools.get_official_form_schema()
    assert "properties" in schema and "fields" in schema["properties"]
    form_props = schema["properties"]
    for key in ("version", "helpText", "guidance", "applicantGuidance"):
        assert key in form_props
    field_props = form_props["fields"]["items"]["properties"]
    for key in ("order", "fillingRules", "examples", "condition", "computed", "payment"):
        assert key in field_props

    types = fb_tools.list_supported_field_types()
    assert "text" in types and "payment" in types and "computed" in types

    examples = fb_tools.get_example_forms()
    assert isinstance(examples, list)
    assert len(examples) >= 1
    for ex in examples:
        assert "id" in ex and "title" in ex and "fields" in ex


def test_schema_operators_include_membership_and_comparisons() -> None:
    from app.form_builder.schema import condition_operators

    operators = condition_operators()
    for op in ("in", "notIn", "greaterThanOrEqual", "lessThanOrEqual"):
        assert op in operators


def test_condition_in_and_not_in() -> None:
    membership = {
        "logic": "and",
        "clauses": [
            {"variableId": "type", "operator": "in", "value": "annual,sick,unpaid"}
        ],
    }
    assert form_service._eval_condition(membership, {"type": "sick"}) is True
    assert form_service._eval_condition(membership, {"type": "maternity"}) is False

    array_membership = {
        "logic": "and",
        "clauses": [
            {"variableId": "type", "operator": "in", "value": ["annual", "sick"]}
        ],
    }
    assert form_service._eval_condition(array_membership, {"type": "annual"}) is True

    exclusion = {
        "logic": "and",
        "clauses": [
            {"variableId": "type", "operator": "notIn", "value": "annual,sick"}
        ],
    }
    assert form_service._eval_condition(exclusion, {"type": "unpaid"}) is True
    assert form_service._eval_condition(exclusion, {"type": "sick"}) is False


def test_computed_field_is_evaluated_during_submission_validation() -> None:
    definition = form_service.normalize_definition(
        {
            "id": "computed_form",
            "title": "فرم محاسبه‌ای",
            "fields": [
                {"name": "quantity", "label": "تعداد", "type": "number"},
                {"name": "price", "label": "قیمت", "type": "number"},
                {
                    "name": "total",
                    "label": "مبلغ کل",
                    "type": "computed",
                    "computed": {
                        "formula": {
                            "tokens": [
                                {"kind": "variable", "variableId": "quantity"},
                                {"kind": "operator", "value": "*"},
                                {"kind": "variable", "variableId": "price"},
                            ]
                        }
                    },
                },
            ],
        }
    )

    cleaned = form_service.validate_submission(
        definition,
        {"quantity": "4", "price": "25"},
    )

    assert cleaned["total"] == 100.0


def test_computed_field_resolves_builder_ids() -> None:
    """Formulas authored in the admin editor reference builder ids, not names."""
    definition = form_service.normalize_definition(
        {
            "id": "builder_computed_form",
            "title": "فرم ویرایشگر",
            "fields": [
                {"id": "field-a", "label": "الف", "type": "number"},
                {"id": "field-b", "slug": "field_b", "label": "ب", "type": "number"},
                {
                    "id": "field-c",
                    "label": "حاصل",
                    "type": "computed",
                    "computed": {
                        "formula": {
                            "tokens": [
                                {"kind": "variable", "variableId": "field-a"},
                                {"kind": "operator", "value": "+"},
                                {"kind": "variable", "variableId": "field-b"},
                            ]
                        }
                    },
                },
            ],
        }
    )

    cleaned = form_service.validate_submission(
        definition,
        {"field-a": "3", "field-b": "9"},
    )

    assert cleaned["field_c"] == 12.0


def test_validate_submission_accepts_builder_id_keys() -> None:
    definition = form_service.normalize_definition(
        {
            "id": "builder_key_form",
            "title": "فرم کلید ویرایشگر",
            "fields": [
                {
                    "id": "field-name",
                    "label": "نام",
                    "type": "text",
                    "required": True,
                }
            ],
        }
    )

    cleaned = form_service.validate_submission(definition, {"field-name": "  علی  "})

    assert cleaned["field_name"] == "علی"
    assert cleaned["field-name"] == "علی"


def test_conditional_required_resolves_builder_ids() -> None:
    definition = form_service.normalize_definition(
        {
            "id": "builder_condition_form",
            "title": "فرم شرط ویرایشگر",
            "fields": [
                {"id": "field-kind", "label": "نوع", "type": "select", "options": ["a", "b"]},
                {
                    "id": "field-other",
                    "label": "سایر",
                    "type": "text",
                    "requiredIf": {
                        "logic": "and",
                        "clauses": [
                            {"variableId": "field-kind", "operator": "equals", "value": "a"}
                        ],
                    },
                },
            ],
        }
    )

    with pytest.raises(ValidationError):
        form_service.validate_submission(
            definition,
            {"field-kind": "a", "field-other": ""},
        )

    cleaned = form_service.validate_submission(
        definition,
        {"field-kind": "b", "field-other": ""},
    )
    assert cleaned["field_other"] == ""


def test_process_validation_evaluates_computed_fields() -> None:
    from app.services import process_flow_service

    fields = [
        {"id": "quantity", "slug": "quantity", "label": "تعداد", "type": "number"},
        {"id": "price", "slug": "price", "label": "قیمت", "type": "number"},
        {
            "id": "total",
            "slug": "total",
            "label": "جمع",
            "type": "computed",
            "computed": {
                "formula": {
                    "tokens": [
                        {"kind": "variable", "variableId": "quantity"},
                        {"kind": "operator", "value": "*"},
                        {"kind": "variable", "variableId": "price"},
                    ]
                }
            },
        },
    ]

    cleaned = process_flow_service.validate_application(
        [
            (
                {"form_id": "computed_process_form", "title": "فرم", "fields": fields},
                {"quantity": "4", "price": "25"},
            )
        ]
    )

    values = cleaned["computed_process_form"]
    assert values["total"] == 100.0


def test_validate_form_json_accepts_nested_condition_reference() -> None:
    payload = {
        **VALID_FORM,
        "fields": [
            {
                "name": "details",
                "label": "جزئیات",
                "type": "section",
                "subFields": [
                    {"name": "kind", "label": "نوع", "type": "select", "options": ["a", "b"]},
                    {
                        "name": "other",
                        "label": "سایر",
                        "type": "text",
                        "condition": {
                            "logic": "and",
                            "clauses": [
                                {"variableId": "kind", "operator": "in", "value": "a,b"}
                            ],
                        },
                    },
                ],
            }
        ],
    }
    result = form_service.validate_form_json(payload)
    assert result["errors"] == []


def test_agent_accepts_image_without_breaking_text_flow(monkeypatch: pytest.MonkeyPatch) -> None:
    form_json = json.dumps(
        {
            "id": "image_form",
            "title": "فرم از تصویر",
            "fields": [{"name": "title", "label": "عنوان", "type": "text"}],
        },
        ensure_ascii=False,
    )
    captured: list[Any] = []

    class RecordingModel:
        content = form_json

        def invoke(self, messages: list[Any]) -> AIMessage:
            captured.extend(messages)
            return AIMessage(content=self.content)

    fake = RecordingModel()
    monkeypatch.setattr("app.form_builder.agent.get_chat_model", lambda *a, **k: None)
    monkeypatch.setattr("app.form_builder.agent.get_llm", lambda: fake)

    db = _db_session()
    try:
        result = build_form_from_description(
            description="فرم را از روی تصویر بساز",
            image_bytes=b"\x89PNG\r\n\x1a\nfake",
            image_filename="form.png",
            db=db,
        )
    finally:
        db.close()

    assert result["validation"]["errors"] == []
    assert result["form_json"]["id"] == "image_form"
    assert captured, "the model should have been invoked"
    human_content = captured[-1][1]
    assert isinstance(human_content, list)
    assert any(part.get("type") == "image_url" for part in human_content if isinstance(part, dict))


# ---------------------------------------------------------------------------
# Admin API
# ---------------------------------------------------------------------------

def test_agent_draft_round_trips_through_the_builder_schema() -> None:
    form_id = f"round_trip_{uuid.uuid4().hex[:8]}"
    db = _db_session()
    try:
        saved = form_service.save_admin_form(
            db,
            {
                "id": form_id,
                "title": "فرم رفت و برگشت",
                "submitLabel": "ثبت نهایی",
                "helpText": "خط اول\\nخط دوم",
                "version": "2.3",
                "fields": [
                    {
                        "name": "quantity",
                        "label": "تعداد",
                        "type": "number",
                        "fillingRules": "عدد صحیح",
                        "examples": "۳",
                    },
                    {
                        "name": "details",
                        "label": "جزئیات",
                        "type": "group",
                        "subFields": [
                            {"name": "note", "label": "توضیح", "type": "textarea"},
                        ],
                    },
                    {
                        "name": "total",
                        "label": "جمع",
                        "type": "computed",
                        "computed": {
                            "formula": {
                                "tokens": [
                                    {"kind": "variable", "variableId": "quantity"},
                                    {"kind": "operator", "value": "*"},
                                    {"kind": "number", "value": "2"},
                                ]
                            }
                        },
                    },
                ],
            },
        )
        loaded = form_service.get_admin_form(db, form_id)
    finally:
        db.close()

    assert saved["id"] == form_id
    assert loaded is not None
    assert loaded["submitLabel"] == "ثبت نهایی"
    assert loaded["helpText"] == "خط اول\\nخط دوم"
    assert loaded["version"] == "2.3"
    fields = loaded["fields"]
    assert fields[0]["fillingRules"] == "عدد صحیح"
    assert fields[0]["examples"] == "۳"
    assert fields[1]["type"] == "group"
    assert fields[1]["subFields"][0]["name"] == "note"
    assert fields[2]["computed"]["formula"]["tokens"][0]["variableId"] == "quantity"


def test_form_builder_chat_endpoint_returns_draft_and_persists(
    client, employee_auth, monkeypatch: pytest.MonkeyPatch
) -> None:
    form_id = f"api_form_{uuid.uuid4().hex[:8]}"
    captured: dict[str, Any] = {}

    def fake_build(**kwargs):
        captured.update(kwargs)
        return {
            "form_json": {
                "id": form_id,
                "title": "فرم ساخته‌شده با API",
                "fields": [
                    {"name": "full_name", "label": "نام", "type": "text", "required": True}
                ],
            },
            "validation": {"errors": [], "warnings": []},
            "clarifying_questions": [],
            "raw_response": "{}",
        }

    monkeypatch.setattr(
        "app.api.routers.form_builder.build_form_from_description", fake_build
    )

    response = client.post(
        "/api/admin/form-builder/chat",
        data={"text": "فرم مشخصات فردی"},
        headers=employee_auth["headers"],
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["form_json"]["id"] == form_id
    assert payload["validation"]["errors"] == []
    assert payload["saved_id"] == form_id
    assert captured["description"] == "فرم مشخصات فردی"
    assert captured["image_bytes"] is None


def test_form_builder_chat_endpoint_accepts_uploaded_image(
    client, employee_auth, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, Any] = {}

    def fake_build(**kwargs):
        captured.update(kwargs)
        return {
            "form_json": {},
            "validation": {"errors": ["تصویر برای آزمون"], "warnings": []},
            "clarifying_questions": [],
            "raw_response": "",
        }

    monkeypatch.setattr(
        "app.api.routers.form_builder.build_form_from_description", fake_build
    )

    response = client.post(
        "/api/admin/form-builder/chat",
        data={"text": ""},
        files={"image": ("form.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
        headers=employee_auth["headers"],
    )

    assert response.status_code == 200
    assert captured["image_bytes"] == b"\x89PNG\r\n\x1a\nfake"
    assert captured["image_filename"] == "form.png"


def test_form_builder_chat_endpoint_requires_admin(client) -> None:
    response = client.post(
        "/api/admin/form-builder/chat",
        data={"text": "فرم نمونه"},
    )
    assert response.status_code in {401, 403}

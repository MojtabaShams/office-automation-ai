from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.core.exceptions import NotFound, PermissionDenied
from app.services import process_access_service


def _user(role: str, role_id: str, user_id: str) -> SimpleNamespace:
    return SimpleNamespace(role=role, role_id=role_id, id=user_id)


def _steps() -> list[dict]:
    return [
        {
            "id": "customer-intake",
            "assignee": {"kind": "applicant"},
            "forms": [{"form_id": "customer-form"}],
        },
        {
            "id": "employee-review",
            "assignee": {"kind": "role", "accessLevelId": "role-employee"},
            "forms": [{"form_id": "employee-form"}],
        },
        {
            "id": "manager-review",
            "assignee": {"kind": "role", "accessLevelId": "role-manager"},
            "forms": [{"form_id": "manager-form"}],
        },
    ]


def test_applicant_sees_staff_stages_locked_without_their_forms() -> None:
    applicant = _user("applicant", "role-applicant", "applicant-1")

    payload = process_access_service.filter_stepper_for_user(
        {"steps": _steps()}, applicant
    )

    assert [step["id"] for step in payload["steps"]] == [
        "customer-intake",
        "employee-review",
        "manager-review",
    ]
    assert payload["steps"][0]["canAct"] is True
    assert payload["steps"][0]["forms"][0]["form_id"] == "customer-form"
    assert all(step["locked"] for step in payload["steps"][1:])
    assert all(step["forms"] == [] for step in payload["steps"][1:])
    assert payload["canSubmit"] is True


def test_employee_sees_only_employee_stages() -> None:
    employee = _user("employee", "role-employee", "employee-1")

    payload = process_access_service.filter_stepper_for_user(
        {"steps": _steps()}, employee
    )

    assert [step["id"] for step in payload["steps"]] == ["employee-review"]
    assert payload["steps"][0]["canAct"] is True
    assert payload["steps"][0]["forms"][0]["form_id"] == "employee-form"
    assert payload["canSubmit"] is False


@pytest.mark.parametrize(
    "user",
    [
        _user("applicant", "role-applicant", "applicant-1"),
        _user("employee", "role-employee", "employee-1"),
    ],
)
def test_manager_only_process_is_inaccessible_to_customers_and_employees(
    user: SimpleNamespace,
) -> None:
    with pytest.raises(NotFound):
        process_access_service.require_process_access(
            user, {"stages": [_steps()[2]]}
        )


def test_user_cannot_act_on_another_roles_stage() -> None:
    employee = _user("employee", "role-employee", "employee-1")

    with pytest.raises(PermissionDenied):
        process_access_service.require_stage_action(employee, _steps()[2])


def test_applicant_cannot_advance_case_from_a_staff_stage() -> None:
    applicant = _user("applicant", "role-applicant", "applicant-1")
    case = SimpleNamespace(
        applicant_id=applicant.id,
        current_stage_id="employee-review",
        snapshot={"stages": _steps()},
    )

    process_access_service.require_case_access(applicant, case)
    with pytest.raises(PermissionDenied):
        process_access_service.require_case_access(applicant, case, action=True)

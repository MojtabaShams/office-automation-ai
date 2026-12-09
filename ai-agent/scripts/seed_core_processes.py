"""Reset demo processes and publish the core service-desk processes."""

from __future__ import annotations

import copy

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models.process import ProcessCase, ProcessDefinitionRow
from app.repositories import role_repo
from app.services import form_service, process_service, role_service


def _leave_process(employee_role_id: str, review_role_id: str) -> dict:
    return {
        "id": "process-leave",
        "code": "LEAVE",
        "title": "درخواست مرخصی",
        "department": "منابع انسانی",
        "description": "ثبت و پیگیری درخواست مرخصی کارکنان.",
        "stages": [
            {
                "id": "leave-applicant",
                "title": "ثبت درخواست مرخصی",
                "guidance": "اطلاعات درخواست مرخصی را کامل کنید.",
                "assignee": {"kind": "role", "accessLevelId": employee_role_id},
                "slaDays": 1,
                "formIds": ["leave_request"],
                "formVersions": {"leave_request": "1.0"},
                "routeRules": [],
                "defaultNextStageId": "leave-review",
            },
            {
                "id": "leave-review",
                "title": "بررسی مدیر" if review_role_id != employee_role_id else "بررسی منابع انسانی",
                "guidance": (
                    "مدیر درخواست را بررسی می‌کند."
                    if review_role_id != employee_role_id
                    else "کارشناس منابع انسانی درخواست را بررسی می‌کند."
                ),
                "assignee": {"kind": "role", "accessLevelId": review_role_id},
                "slaDays": 3,
                "formIds": [],
                "formVersions": {},
                "routeRules": [],
                "defaultNextStageId": process_service.ROUTE_COMPLETE,
            },
        ],
        "computedFields": [],
    }


def _construction_process(employee_role_id: str) -> dict:
    return {
        "id": "process-construction-permit",
        "code": "CONSTRUCTION",
        "title": "پروانه ساختمانی",
        "department": "شهرداری",
        "description": "ثبت درخواست و پیگیری صدور پروانه ساختمانی.",
        "stages": [
            {
                "id": "permit-applicant",
                "title": "ثبت اطلاعات متقاضی",
                "guidance": "اطلاعات ملک و متقاضی را تکمیل کنید.",
                "assignee": {"kind": "applicant"},
                "slaDays": 2,
                "formIds": ["construction_permit"],
                "formVersions": {"construction_permit": "1.0"},
                "routeRules": [],
                "defaultNextStageId": "permit-document-review",
            },
            {
                "id": "permit-document-review",
                "title": "بررسی مدارک",
                "guidance": "کارشناسان مدارک ملک را بررسی می‌کنند.",
                "assignee": {"kind": "role", "accessLevelId": employee_role_id},
                "slaDays": 5,
                "formIds": [],
                "formVersions": {},
                "routeRules": [],
                "defaultNextStageId": "permit-technical-review",
            },
            {
                "id": "permit-technical-review",
                "title": "بازرسی فنی",
                "guidance": "نتیجه بازرسی فنی و نقشه‌های ساختمان بررسی می‌شود.",
                "assignee": {"kind": "role", "accessLevelId": employee_role_id},
                "slaDays": 7,
                "formIds": [],
                "formVersions": {},
                "routeRules": [],
                "defaultNextStageId": process_service.ROUTE_COMPLETE,
            },
        ],
        "computedFields": [],
    }


def _complaint_process(employee_role_id: str) -> dict:
    return {
        "id": "process-complaint",
        "code": "COMPLAINT",
        "title": "ثبت شکایت",
        "department": "رسیدگی به شکایات",
        "description": "ثبت شکایت درباره خدمات سازمان و پیگیری نتیجه رسیدگی.",
        "stages": [
            {
                "id": "complaint-submission",
                "title": "ثبت شکایت",
                "guidance": "موضوع، شرح شکایت و اطلاعات پیگیری را تکمیل کنید.",
                "assignee": {"kind": "applicant"},
                "slaDays": 1,
                "formIds": ["complaint"],
                "formVersions": {"complaint": "1.0"},
                "routeRules": [],
                "defaultNextStageId": "complaint-review",
            },
            {
                "id": "complaint-review",
                "title": "بررسی شکایت",
                "guidance": "شکایت را بررسی و در صورت نیاز به واحد مسئول ارجاع کنید.",
                "assignee": {"kind": "role", "accessLevelId": employee_role_id},
                "slaDays": 5,
                "formIds": [],
                "formVersions": {},
                "routeRules": [],
                "defaultNextStageId": process_service.ROUTE_COMPLETE,
            },
        ],
        "computedFields": [],
    }


def _suggestion_feedback_process(employee_role_id: str) -> dict:
    return {
        "id": "process-suggestion-feedback",
        "code": "FEEDBACK",
        "title": "ثبت پیشنهادات و انتقادات",
        "department": "دبیرخانه",
        "description": "ثبت پیشنهاد، انتقاد یا بازخورد برای بهبود خدمات سازمان.",
        "stages": [
            {
                "id": "feedback-submission",
                "title": "ثبت پیشنهاد یا انتقاد",
                "guidance": "نوع بازخورد، موضوع و شرح آن را وارد کنید.",
                "assignee": {"kind": "applicant"},
                "slaDays": 1,
                "formIds": ["suggestion_feedback"],
                "formVersions": {"suggestion_feedback": "1.0"},
                "routeRules": [],
                "defaultNextStageId": "feedback-review",
            },
            {
                "id": "feedback-review",
                "title": "بررسی بازخورد",
                "guidance": "بازخورد را بررسی و به واحد مربوطه ارجاع کنید.",
                "assignee": {"kind": "role", "accessLevelId": employee_role_id},
                "slaDays": 5,
                "formIds": [],
                "formVersions": {},
                "routeRules": [],
                "defaultNextStageId": process_service.ROUTE_COMPLETE,
            },
        ],
        "computedFields": [],
    }


def seed_core_processes(db: Session, *, reset: bool = False) -> None:
    role_service.ensure_default_roles(db)
    employee_role = role_repo.get_role_by_code(db, "employee")
    if employee_role is None:
        raise RuntimeError("The employee role must exist before core processes can be seeded.")
    manager_role = role_repo.get_role_by_code(db, "manager")
    review_role_id = manager_role.id if manager_role is not None else employee_role.id

    if reset:
        db.execute(delete(ProcessCase))
        db.execute(delete(ProcessDefinitionRow))
        db.flush()

    forms = {form["form_id"]: form for form in form_service.list_forms(db, active_only=False)}
    defaults = (
        _leave_process(employee_role.id, review_role_id),
        _construction_process(employee_role.id),
        _complaint_process(employee_role.id),
        _suggestion_feedback_process(employee_role.id),
    )
    for default in defaults:
        row = db.get(ProcessDefinitionRow, default["id"])
        if row is None:
            row = process_service.upsert_definition(db, default, None)
            process_service.publish_definition(db, row.id, default, None, forms)
            continue

        published = copy.deepcopy(row.published_json or row.draft_json or default)
        stages = published.get("stages") or []
        if not stages:
            published = default
            stages = published["stages"]
        assignments_changed = False
        for index, stage in enumerate(stages):
            assigned = stage.get("assignee") or {}
            default_stages = default.get("stages") or []
            if (
                assigned.get("kind") == "role"
                and assigned.get("accessLevelId") in {"role-employee", "role-manager"}
                and index < len(default_stages)
            ):
                stage["assignee"] = copy.deepcopy(default_stages[index].get("assignee") or {})
                if default["id"] == "process-leave" and index == 1:
                    stage["title"] = default_stages[index].get("title")
                    stage["guidance"] = default_stages[index].get("guidance")
                assignments_changed = True
        if not row.published_json or assignments_changed:
            row = process_service.upsert_definition(db, published, None)
            process_service.publish_definition(db, row.id, published, None, forms)


def main() -> None:
    db = SessionLocal()
    try:
        form_service.sync_forms_from_disk(db)
        seed_core_processes(db, reset=True)
        db.commit()
        print(
            "Seeded processes: درخواست مرخصی, پروانه ساختمانی, ثبت شکایت, "
            "ثبت پیشنهادات و انتقادات"
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()

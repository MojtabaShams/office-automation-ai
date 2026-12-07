"""Reset demo processes and publish the two core service-desk processes."""

from __future__ import annotations

import copy

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models.process import ProcessCase, ProcessDefinitionRow
from app.services import form_service, process_service


def _leave_process() -> dict:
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
                "assignee": {"kind": "role", "accessLevelId": "role-employee"},
                "slaDays": 1,
                "formIds": ["leave_request"],
                "formVersions": {"leave_request": "1.0"},
                "routeRules": [],
                "defaultNextStageId": "leave-review",
            },
            {
                "id": "leave-review",
                "title": "بررسی مدیر",
                "guidance": "مدیر درخواست را بررسی می‌کند.",
                "assignee": {"kind": "role", "accessLevelId": "role-manager"},
                "slaDays": 3,
                "formIds": [],
                "formVersions": {},
                "routeRules": [],
                "defaultNextStageId": process_service.ROUTE_COMPLETE,
            },
        ],
        "computedFields": [],
    }


def _construction_process() -> dict:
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
                "assignee": {"kind": "role", "accessLevelId": "role-employee"},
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
                "assignee": {"kind": "role", "accessLevelId": "role-employee"},
                "slaDays": 7,
                "formIds": [],
                "formVersions": {},
                "routeRules": [],
                "defaultNextStageId": process_service.ROUTE_COMPLETE,
            },
        ],
        "computedFields": [],
    }


def seed_core_processes(db: Session, *, reset: bool = False) -> None:
    if reset:
        db.execute(delete(ProcessCase))
        db.execute(delete(ProcessDefinitionRow))
        db.flush()

    forms = {form["form_id"]: form for form in form_service.list_forms(db, active_only=False)}
    for default in (_leave_process(), _construction_process()):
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
        if default["id"] == "process-leave":
            assignee = stages[0].get("assignee") or {}
            if assignee != {"kind": "role", "accessLevelId": "role-employee"}:
                stages[0]["assignee"] = {"kind": "role", "accessLevelId": "role-employee"}
                row = process_service.upsert_definition(db, published, None)
                process_service.publish_definition(db, row.id, published, None, forms)
        elif not row.published_json:
            row = process_service.upsert_definition(db, published, None)
            process_service.publish_definition(db, row.id, published, None, forms)


def main() -> None:
    db = SessionLocal()
    try:
        form_service.sync_forms_from_disk(db)
        seed_core_processes(db, reset=True)
        db.commit()
        print("Seeded processes: درخواست مرخصی, پروانه ساختمانی")
    finally:
        db.close()


if __name__ == "__main__":
    main()

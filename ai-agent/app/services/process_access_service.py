"""Role-aware process discovery, stage visibility and case-action authorization."""

from __future__ import annotations

from typing import Any

from app.core.exceptions import NotFound, PermissionDenied
from app.models.process import ProcessCase
from app.models.user import User


def _as_dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _role_code(user: User) -> str:
    return str(getattr(user, "role", "applicant") or "applicant").casefold()


def is_admin(user: User) -> bool:
    return _role_code(user) in {"super_admin", "admin"}


def is_applicant(user: User) -> bool:
    return _role_code(user) == "applicant"


def stage_assignee(stage: dict) -> dict:
    return _as_dict(stage.get("assignee"))


def can_act_on_stage(user: User, stage: dict) -> bool:
    if is_admin(user):
        return True

    assignee = stage_assignee(stage)
    if assignee.get("kind") == "applicant":
        return is_applicant(user)
    if assignee.get("kind") == "role":
        return bool(user.role_id) and assignee.get("accessLevelId") == user.role_id
    if assignee.get("kind") == "employee":
        return assignee.get("employeeId") == user.id
    return False


def can_view_process(user: User, snapshot: dict) -> bool:
    stages = snapshot.get("stages")
    if not isinstance(stages, list):
        return False
    if is_admin(user):
        return True
    return any(
        can_act_on_stage(user, _as_dict(stage))
        for stage in stages
        if isinstance(stage, dict)
    )


def require_process_access(user: User, snapshot: dict) -> None:
    if not can_view_process(user, snapshot):
        raise NotFound("این فرایند برای نقش کاربری شما در دسترس نیست.")


def require_stage_action(user: User, stage: dict) -> None:
    if not can_act_on_stage(user, stage):
        raise PermissionDenied("نقش کاربری شما اجازه اقدام در این مرحله را ندارد.")


def can_view_case(user: User, case: ProcessCase) -> bool:
    if is_admin(user):
        return True
    stage_id = case.current_stage_id
    if not stage_id:
        return False
    snapshot = _as_dict(case.snapshot)
    stages = snapshot.get("stages")
    if not isinstance(stages, list):
        return False
    stage = next(
        (
            _as_dict(item)
            for item in stages
            if isinstance(item, dict) and item.get("id") == stage_id
        ),
        None,
    )
    return bool(stage and can_act_on_stage(user, stage))


def require_case_access(user: User, case: ProcessCase, *, action: bool = False) -> dict:
    if is_applicant(user):
        if case.applicant_id != user.id:
            raise NotFound("پرونده موردنظر یافت نشد.")
    elif not can_view_case(user, case):
        raise NotFound("پرونده موردنظر یافت نشد.")
    stage_id = case.current_stage_id
    stage = next(
        (
            _as_dict(item)
            for item in _as_dict(case.snapshot).get("stages", [])
            if isinstance(item, dict) and item.get("id") == stage_id
        ),
        {},
    )
    if action:
        require_stage_action(user, stage)
    return stage


def filter_stepper_for_user(payload: dict, user: User) -> dict:
    """Keep process stages visible under the actor's role and mark locked stages."""
    snapshot = {"stages": payload.get("steps") or []}
    if not is_admin(user):
        snapshot = {"stages": payload.get("steps") or []}
        require_process_access(user, snapshot)
    elif not can_view_process(user, snapshot):
        raise NotFound("این فرایند برای نقش کاربری شما در دسترس نیست.")

    case = _as_dict(payload.get("case"))
    current_stage_id = case.get("currentStageId")
    if current_stage_id:
        active_step = next(
            (
                step
                for step in payload.get("steps") or []
                if step.get("id") == current_stage_id and can_act_on_stage(user, step)
            ),
            None,
        )
    else:
        active_step = next(
            (
                step
                for step in payload.get("steps") or []
                if can_act_on_stage(user, step)
            ),
            None,
        )

    filtered_steps = []
    for step in payload.get("steps") or []:
        can_view = (
            is_admin(user)
            or is_applicant(user)
            or can_act_on_stage(user, step)
        )
        if not can_view:
            continue
        can_act = step is active_step
        filtered_steps.append(
            {
                **step,
                "visible": True,
                "canAct": can_act,
                "locked": not can_act,
                "collectsInput": can_act,
                "forms": (step.get("forms") or []) if can_act else [],
            }
        )

    if payload.get("case"):
        can_submit = False
    elif "canSubmit" in payload:
        can_submit = bool(payload["canSubmit"])
    else:
        first_stage = next(iter(payload.get("steps") or []), {})
        can_submit = bool(first_stage and can_act_on_stage(user, first_stage))
    return {**payload, "steps": filtered_steps, "canSubmit": can_submit}


def filter_consultation_summary(summary: dict, stepper: dict, user: User) -> dict:
    """Keep summary stage, document and fee details within the user's visible stages."""
    if is_admin(user):
        return summary

    active_steps = [
        step for step in stepper.get("steps") or [] if step.get("canAct")
    ]
    visible_steps = stepper.get("steps") or []
    active_form_ids = {
        str(form.get("form_id"))
        for step in active_steps
        for form in step.get("forms") or []
        if form.get("form_id")
    }
    active_form_titles = {
        str(form.get("title"))
        for step in active_steps
        for form in step.get("forms") or []
        if form.get("title")
    }
    stages = [
        {
            "index": step.get("index"),
            "title": step.get("title"),
            "assignee": step.get("responsibleUnit"),
            "slaDays": step.get("slaDays"),
            "forms": [
                form.get("title")
                for form in step.get("forms") or []
                if form.get("title")
            ],
        }
        for step in visible_steps
    ]
    documents = [
        item
        for item in summary.get("requiredDocuments") or []
        if str(item.get("formId")) in active_form_ids
    ]
    fees = [
        item
        for item in summary.get("fees") or []
        if not item.get("formTitle") or str(item.get("formTitle")) in active_form_titles
    ]
    filtered = {
        **summary,
        "stages": stages,
        "requiredDocuments": documents,
        "fees": fees,
        "conditions": [],
        "overrides": {
            key: value
            for key, value in (summary.get("overrides") or {}).items()
            if key == "estimatedDurationDays"
        },
        "prerequisites": "",
    }
    filtered["requiredDocumentsText"] = "؛ ".join(
        f"{item['label']}{' (الزامی)' if item.get('required') else ''}"
        for item in documents
    )
    filtered["feesText"] = "؛ ".join(
        (
            f"{item['label']}: {item['amount']:,} تومان"
            if item.get("amount")
            else f"{item['label']}: {item.get('note') or ''}"
        )
        for item in fees
    )
    filtered["auto"] = {
        **(summary.get("auto") or {}),
        "requiredDocumentsText": filtered["requiredDocumentsText"],
        "feesText": filtered["feesText"],
    }
    if not is_applicant(user):
        visible_duration = sum(
            step.get("slaDays", 0)
            for step in visible_steps
            if isinstance(step.get("slaDays"), int)
        )
        filtered["estimatedDurationDays"] = visible_duration
        filtered["estimatedDurationBasis"] = "visible-stages"
        filtered["overrides"] = {}
        filtered["auto"]["estimatedDurationDays"] = visible_duration
        filtered["auto"]["estimatedDurationBasis"] = "visible-stages"
    filtered["summaryText"] = (
        f"پروسه «{filtered.get('title')}»"
        + (f" — واحد {filtered['department']}" if filtered.get("department") else "")
    )
    if stages:
        filtered["summaryText"] += "\nمراحل:\n" + "\n".join(
            f"  {stage['index']}. {stage['title']} — {stage['assignee']} — "
            f"{stage['slaDays']} روز — فرم: {', '.join(stage['forms']) or 'بدون فرم'}"
            for stage in stages
        )
    if filtered["requiredDocumentsText"]:
        filtered["summaryText"] += f"\nمدارک لازم: {filtered['requiredDocumentsText']}"
    if filtered["feesText"]:
        filtered["summaryText"] += f"\nهزینه‌ها: {filtered['feesText']}"
    if filtered.get("estimatedDurationDays"):
        filtered["summaryText"] += f"\nمدت تقریبی: {filtered['estimatedDurationDays']} روز"
    return filtered


def filter_process_definition(definition: dict, user: User) -> dict:
    """Apply stage visibility rules to a process definition returned by an API."""
    stages = [
        _as_dict(stage)
        for stage in definition.get("stages") or []
        if isinstance(stage, dict)
    ]
    require_process_access(user, {"stages": stages})
    if is_admin(user):
        return definition

    active_stage = next(
        (stage for stage in stages if can_act_on_stage(user, stage)),
        None,
    )
    visible = []
    for stage in stages:
        can_view = is_applicant(user) or can_act_on_stage(user, stage)
        if not can_view:
            continue
        can_act = stage is active_stage
        visible_stage = {
            key: value
            for key, value in stage.items()
            if key not in {"routeRules", "defaultNextStageId", "formVersions"}
        }
        visible.append(
            {
                **visible_stage,
                "visible": True,
                "canAct": can_act,
                "locked": not can_act,
                "formIds": list(stage.get("formIds") or []) if can_act else [],
            }
        )
    safe = {
        key: definition[key]
        for key in (
            "id",
            "code",
            "title",
            "department",
            "description",
            "icon",
            "status",
            "version",
            "activeCases",
        )
        if key in definition
    }
    return {**safe, "stages": visible}


__all__ = [
    "can_act_on_stage",
    "can_view_process",
    "can_view_case",
    "filter_consultation_summary",
    "filter_process_definition",
    "filter_stepper_for_user",
    "is_admin",
    "is_applicant",
    "require_process_access",
    "require_case_access",
    "require_stage_action",
]

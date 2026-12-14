"""Form Builder Agent admin endpoints.

Separate from the helpdesk agent.  All routes require admin privileges.

``POST /api/admin/form-builder/chat`` accepts a text description and/or an uploaded
image and returns a draft form definition (JSON) plus validation messages.  The
frontend can load the returned JSON directly into the dual-view editor.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.core.dependencies import db_session, require_admin
from app.models.user import User
from app.schemas.common import ok
from app.services import form_service

from app.form_builder.agent import build_form_from_description

router = APIRouter(prefix="/api/admin", tags=["admin-form-builder"])
logger = logging.getLogger(__name__)


@router.post("/form-builder/chat")
def form_builder_chat(
    text: str | None = Form(default=None),
    image: UploadFile | None = File(default=None),
    user: User = Depends(require_admin),
    db: Session = Depends(db_session),
) -> dict:
    """Build or refine a form from a description and/or an uploaded image.

    Returns the draft form JSON plus validation messages.  When the input is
    ambiguous, ``clarifying_questions`` is non-empty and no form is produced.
    """
    image_bytes: bytes | None = None
    image_filename: str | None = None
    if image is not None:
        image_bytes = image.file.read()
        image_filename = image.filename
        if len(image_bytes) > 10 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="حجم تصویر باید کمتر از ۱۰ مگابایت باشد.")

    result = build_form_from_description(
        description=text or "",
        image_bytes=image_bytes,
        image_filename=image_filename,
        db=db,
        actor_id=user.id,
    )

    clarifying = result.get("clarifying_questions") or []
    if clarifying:
        return ok(
            "لطفاً تکمیل مشخصات فرم.",
            form_json={},
            validation={"errors": [], "warnings": []},
            clarifying_questions=clarifying,
            saved_id=None,
            raw_response=result.get("raw_response") or "",
        )

    form_json = result.get("form_json") or {}
    validation = result.get("validation") or {"errors": [], "warnings": []}

    # Auto-persist as a builder draft when the form is structurally valid.  Using
    # ``save_admin_form`` keeps the raw official schema (ids, conditions, formulas,
    # payment settings) so the dual-view editor can reopen it without loss.
    saved_id = None
    if not validation.get("errors") and form_json.get("id") and form_json.get("fields"):
        try:
            saved = form_service.save_admin_form(db, form_json, actor_id=user.id)
            saved_id = saved.get("id")
        except Exception as exc:  # pragma: no cover - persistence should not fail the turn
            logger.warning("Could not persist form builder draft: %s", exc)
            validation.setdefault("warnings", []).append(
                "فرم تولید شد اما ذخیره خودکار در پایگاه داده انجام نشد."
            )

    return ok(
        "تعریف فرم تولید شد.",
        form_json=form_json,
        validation=validation,
        clarifying_questions=[],
        saved_id=saved_id,
        raw_response=result.get("raw_response") or "",
    )

"""Tools used by the Form Builder Agent.

These are plain Python functions (wrapped as LangChain tools where useful) that the
agent calls to stay within the official schema:

* ``get_official_form_schema`` - the canonical schema definition
* ``get_example_forms`` - 2-3 real example forms from the project
* ``validate_form_json`` - structural + semantic validation (messages, not exceptions)
* ``list_supported_field_types`` - every field type the schema supports
* ``list_payment_gateways`` - active payment gateways for ``payment`` fields
* ``save_draft_form`` - persist a draft form to the database
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.exceptions import ValidationError
from app.services import form_service, gateway_service

from .schema import SUPPORTED_FIELD_TYPES, official_schema_dict


def get_official_form_schema() -> dict[str, Any]:
    """Return the official form schema (JSON Schema subset, camelCase keys)."""
    return official_schema_dict()


def get_example_forms() -> list[dict[str, Any]]:
    """Return 2-3 real example forms from ``ai-agent/forms/``.

    Only forms that validate cleanly under the normaliser are returned, so the agent
    always sees correct examples.
    """
    forms_dir: Path = settings.FORMS_DIR
    preferred = ["leave_request", "construction_permit", "mission_request"]
    examples: list[dict[str, Any]] = []
    for form_id in preferred:
        path = forms_dir / f"{form_id}.json"
        if not path.exists():
            continue
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            form_service.normalize_definition(raw)  # raises if invalid
        except (ValidationError, OSError, json.JSONDecodeError):
            continue
        examples.append(raw)
        if len(examples) >= 3:
            break
    return examples


def validate_form_json(definition: dict[str, Any], db=None) -> dict[str, list[str]]:
    """Validate a form definition and return ``{"errors", "warnings"}`` messages."""
    return form_service.validate_form_json(definition, db=db)


def list_supported_field_types() -> list[str]:
    """Return every field type the official schema supports."""
    return list(SUPPORTED_FIELD_TYPES)


def list_payment_gateways(db) -> list[dict[str, Any]]:
    """Return active payment gateways (id, bankName, masked key, isActive)."""
    return gateway_service.list_gateways(db, active_only=True)


def save_draft_form(db, definition: dict[str, Any], *, actor_id: str | None = None) -> dict[str, Any]:
    """Persist a draft form definition and return its admin builder payload."""
    return form_service.save_admin_form(db, definition, actor_id=actor_id)

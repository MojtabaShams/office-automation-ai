"""Form Builder Agent package.

Separate from the helpdesk agent. Produces or refines form definitions that strictly
conform to the official form schema.
"""

from .agent import build_form_from_description
from .prompt import clarifying_prompt, system_prompt
from .schema import (
    CONDITION_OPERATORS,
    FORMULA_FUNCTIONS,
    FORMULA_OPERATORS,
    NUMERIC_FIELD_TYPES,
    NESTED_FIELD_TYPES,
    OFFICIAL_FORM_SCHEMA,
    SUPPORTED_FIELD_TYPES,
    field_type_descriptions,
    official_schema_dict,
)
from .tools import (
    get_example_forms,
    get_official_form_schema,
    list_payment_gateways,
    list_supported_field_types,
    save_draft_form,
    validate_form_json,
)

__all__ = [
    "build_form_from_description",
    "clarifying_prompt",
    "system_prompt",
    "get_example_forms",
    "get_official_form_schema",
    "list_payment_gateways",
    "list_supported_field_types",
    "save_draft_form",
    "validate_form_json",
    "OFFICIAL_FORM_SCHEMA",
    "SUPPORTED_FIELD_TYPES",
    "NESTED_FIELD_TYPES",
    "NUMERIC_FIELD_TYPES",
    "CONDITION_OPERATORS",
    "FORMULA_FUNCTIONS",
    "FORMULA_OPERATORS",
    "official_schema_dict",
    "field_type_descriptions",
]

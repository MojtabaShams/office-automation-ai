"""The official Form Builder schema.

This module is the **single source of truth** for form definitions produced by the
Form Builder Agent and consumed by the dual-view editor.

Every form definition is a JSON object stored in ``forms.schema_json`` (JSONB).  No new
database columns are required: all capabilities (conditions, nested groups, formulas,
multi-line ``helpText`` and payment gateway fields) live inside that JSONB blob.

The schema below is documented as a plain Python dict (a JSON Schema subset) plus
human-readable field descriptions.  It is used by:

* :func:`app.services.form_service.validate_form_json` - structural validation
* The Form Builder Agent system prompt - so the model never invents unsupported types
* The admin API - to return the canonical schema to callers
"""

from __future__ import annotations

#: Canonical field types the editor and backend both support.  The agent must never
#: emit a type outside this set.
SUPPORTED_FIELD_TYPES: list[str] = [
    "text",
    "textarea",
    "number",
    "tel",
    "email",
    "password",
    "select",
    "checkbox",
    "date",
    "time",
    "section",      # nested group container
    "group",        # nested group container (alias of section in UI)
    "repeater",     # repeatable block of sub-fields
    "radio",        # normalised to "select" at persist time
    "boolean",      # normalised to "checkbox" at persist time
    "file",
    "payment",      # payment gateway field
    "computed",     # calculated field evaluated from a formula
]

#: Field types that may carry ``subFields`` (nested groups / repeaters).
NESTED_FIELD_TYPES: set[str] = {"section", "group", "repeater"}

#: Field types whose values are numbers and may appear in formulas.
NUMERIC_FIELD_TYPES: set[str] = {"number", "computed"}

#: Condition operators supported by :func:`app.services.form_service._eval_condition`.
CONDITION_OPERATORS: list[str] = [
    "equals",
    "notEquals",
    "greaterThan",
    "lessThan",
    "greaterThanOrEqual",
    "lessThanOrEqual",
    "contains",
    "isEmpty",
    "isNotEmpty",
    "in",
    "notIn",
]

#: Formula functions supported by :func:`app.services.formula.evaluate_formula`.
FORMULA_FUNCTIONS: list[str] = [
    "sin",
    "cos",
    "tan",
    "sqrt",
    "round",
    "abs",
    "pow",
    "min",
    "max",
]

#: Formula operators supported by the shunting-yard evaluator.
FORMULA_OPERATORS: list[str] = ["+", "-", "*", "/", "%", "^", "(", ")", ","]


# ---------------------------------------------------------------------------
# Official schema (JSON Schema subset, camelCase keys as stored in schema_json)
# ---------------------------------------------------------------------------

OFFICIAL_FORM_SCHEMA: dict = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "title": "Office Automation Form Definition",
    "type": "object",
    "required": ["id", "title", "fields"],
    "properties": {
        "id": {
            "type": "string",
            "pattern": "^[a-z][a-z0-9_]{2,63}$",
            "description": "Stable form identifier (snake_case, e.g. leave_request).",
        },
        "title": {
            "type": "string",
            "minLength": 1,
            "maxLength": 200,
            "description": "Human-readable form title (Persian supported).",
        },
        "description": {
            "type": "string",
            "description": "Optional form description shown to applicants.",
        },
        "category": {
            "type": "string",
            "default": "general",
            "description": "Form category used for listing/filtering.",
        },
        "submitLabel": {
            "type": "string",
            "default": "ارسال",
            "description": "Label of the submit button.",
        },
        "sortOrder": {
            "type": "integer",
            "default": 0,
            "description": "Display order in the form catalogue.",
        },
        "version": {
            "type": "string",
            "default": "1.0",
            "description": "Form definition version label.",
        },
        "helpText": {
            "type": "string",
            "description": "Multi-line guidance shown at the top of the whole form.",
        },
        "guidance": {
            "type": "string",
            "description": "Alias of form-level helpText / applicant guidance.",
        },
        "applicantGuidance": {
            "type": "string",
            "description": "Applicant-facing guidance stored by the admin builder.",
        },
        "code": {
            "type": "string",
            "description": "Admin-facing form code (letters, digits, hyphen).",
        },
        "department": {
            "type": "string",
            "description": "Owning department shown in the admin catalogue.",
        },
        "formType": {
            "type": "string",
            "enum": ["standard", "document", "payment"],
            "default": "standard",
        },
        "status": {
            "type": "string",
            "enum": ["draft", "active", "inactive", "archived"],
            "default": "draft",
        },
        "footerLinks": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["action", "label"],
                "properties": {
                    "action": {"type": "string"},
                    "label": {"type": "string"},
                },
            },
        },
        "requirements": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["title"],
                "properties": {
                    "title": {"type": "string"},
                    "items": {"type": "array", "items": {"type": "string"}},
                },
            },
        },
        "fields": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["name", "label", "type"],
                "properties": {
                    "name": {
                        "type": "string",
                        "pattern": "^[a-zA-Z_][a-zA-Z0-9_]{0,63}$",
                        "description": "Unique field key within the form.",
                    },
                    "label": {
                        "type": "string",
                        "description": "Field label shown to the applicant.",
                    },
                    "type": {
                        "type": "string",
                        "enum": SUPPORTED_FIELD_TYPES,
                        "description": "Field type; must be one of the supported types.",
                    },
                    "required": {
                        "type": "boolean",
                        "default": False,
                        "description": "Whether the field is mandatory.",
                    },
                    "order": {
                        "type": "integer",
                        "minimum": 0,
                        "description": "Explicit display order inside its parent group.",
                    },
                    "placeholder": {
                        "type": "string",
                        "description": "Placeholder text.",
                    },
                    "helpText": {
                        "type": "string",
                        "description": (
                            "Multi-line guidance shown under the field. "
                            "Newlines are preserved."
                        ),
                    },
                    "tooltip": {"type": "string"},
                    "fillingRules": {
                        "type": "string",
                        "description": "Optional human-readable completion rule(s) for the field.",
                    },
                    "examples": {
                        "type": "string",
                        "description": "Optional example value(s) for the field.",
                    },
                    "pattern": {
                        "type": "string",
                        "description": "Regex pattern the value must match.",
                    },
                    "minLength": {"type": "integer", "minimum": 0},
                    "maxLength": {"type": "integer", "minimum": 0},
                    "minValue": {"type": ["integer", "number"]},
                    "maxValue": {"type": ["integer", "number"]},
                    "defaultValue": {},
                    "options": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Options for select/radio/checkbox fields.",
                    },
                    "subFields": {
                        "type": "array",
                        "items": {"$ref": "#/properties/fields/items"},
                        "description": (
                            "Nested fields for section/group/repeater containers."
                        ),
                    },
                    "condition": {
                        "type": "object",
                        "description": (
                            "Conditional visibility rule. Show/hide this field based on "
                            "other field values."
                        ),
                        "properties": {
                            "logic": {
                                "type": "string",
                                "enum": ["and", "or"],
                                "default": "and",
                            },
                            "clauses": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "required": ["variableId", "operator", "value"],
                                    "properties": {
                                        "variableId": {"type": "string"},
                                        "operator": {
                                            "type": "string",
                                            "enum": CONDITION_OPERATORS,
                                        },
                                        "value": {},
                                    },
                                },
                            },
                        },
                    },
                    "visibleIf": {
                        "$ref": "#/properties/fields/items/properties/condition",
                    },
                    "requiredIf": {
                        "$ref": "#/properties/fields/items/properties/condition",
                    },
                    "validation": {
                        "type": "object",
                        "properties": {
                            "pattern": {"type": "string"},
                            "patternMessage": {"type": "string"},
                            "minLength": {"type": "integer"},
                            "maxLength": {"type": "integer"},
                            "min": {"type": ["integer", "number"]},
                            "max": {"type": ["integer", "number"]},
                            "preset": {
                                "type": "string",
                                "enum": ["national_id", "mobile_ir", "postal_code_ir", "iban_ir"],
                            },
                        },
                    },
                    "allowedFileTypes": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "maxFileSizeMb": {"type": "integer", "minimum": 1},
                    "minFiles": {"type": "integer", "minimum": 0},
                    "maxFiles": {"type": "integer", "minimum": 0},
                    "minRows": {"type": "integer", "minimum": 0},
                    "maxRows": {"type": "integer", "minimum": 0},
                    "unit": {"type": "string"},
                    "unitCategory": {"type": "string"},
                    "payment": {
                        "type": "object",
                        "description": (
                            "Payment configuration. Only meaningful when type is "
                            "'payment'. References a configured payment gateway by id."
                        ),
                        "properties": {
                            "gatewayId": {"type": "string"},
                            "bankName": {"type": "string"},
                            "amountSource": {
                                "type": "string",
                                "enum": ["fixed", "form_formula", "process_variable"],
                                "default": "fixed",
                            },
                            "defaultAmount": {"type": ["integer", "number"]},
                            "amountFormula": {
                                "type": "object",
                                "properties": {
                                    "tokens": {
                                        "type": "array",
                                        "items": {
                                            "type": "object",
                                            "properties": {
                                                "kind": {
                                                    "type": "string",
                                                    "enum": [
                                                        "variable",
                                                        "operator",
                                                        "function",
                                                        "number",
                                                    ],
                                                },
                                                "variableId": {"type": "string"},
                                                "value": {"type": "string"},
                                            },
                                        },
                                    },
                                },
                            },
                            "processVariableId": {"type": "string"},
                        },
                    },
                    "computed": {
                        "type": "object",
                        "description": (
                            "Formula configuration. Only meaningful when type is "
                            "'computed'. The formula is evaluated against field values."
                        ),
                        "properties": {
                            "formula": {
                                "type": "object",
                                "properties": {
                                    "tokens": {
                                        "type": "array",
                                        "items": {
                                            "type": "object",
                                            "properties": {
                                                "kind": {
                                                    "type": "string",
                                                    "enum": [
                                                        "variable",
                                                        "operator",
                                                        "function",
                                                        "number",
                                                    ],
                                                },
                                                "variableId": {"type": "string"},
                                                "value": {"type": "string"},
                                            },
                                        },
                                    },
                                },
                            },
                        },
                    },
                },
            },
        },
    },
}

#: Human-readable description of each supported field type, for the system prompt.
FIELD_TYPE_DESCRIPTIONS: dict[str, str] = {
    "text": "یک خط متنی (نام، کد، آدرس و غیره).",
    "textarea": "متن چندخطی (دلیل، توضیحات و غیره).",
    "number": "عدد (تعداد روز، مبلغ، مساحت و غیره).",
    "tel": "شماره تلفن.",
    "email": "پست الکترونیک.",
    "password": "رمز عبور.",
    "select": "انتخاب یکی از گزینه‌ها (نیازمند «گزینه‌ها»).",
    "checkbox": "تأیید/چک‌باکس.",
    "date": "انتخاب تاریخ.",
    "time": "انتخاب زمان.",
    "section": "بخش گروه‌بندی‌کننده که حاوی زیرفیلدها است.",
    "group": "گروه فیلدهای مرتبط (مثل بخش).",
    "repeater": "بلوک تکرارشونده (مثل اعضای خانواده) با subFields.",
    "radio": "انتخاب یک گزینه (در ذخیره به «انتخاب» تبدیل می‌شود).",
    "boolean": "بله/خیر (در ذخیره به «چک‌باکس» تبدیل می‌شود).",
    "file": "آپلود فایل (PDF، تصویر و غیره).",
    "payment": "فیلد پرداخت که به یک درگاه پرداخت ارجاع می‌دهد (gatewayId).",
    "computed": "فیلد محاسبه‌ای که مقدار آن از فرمول به دست می‌آید.",
}

#: Example form definitions shipped with the project (loaded from ai-agent/forms/).
EXAMPLE_FORM_IDS: list[str] = ["leave_request", "construction_permit"]


def official_schema_dict() -> dict:
    """Return a deep copy of the official form schema dict."""
    import copy

    return copy.deepcopy(OFFICIAL_FORM_SCHEMA)


def field_type_descriptions() -> dict[str, str]:
    """Return descriptions of every supported field type."""
    return dict(FIELD_TYPE_DESCRIPTIONS)


def condition_operators() -> list[str]:
    """Return supported condition operators."""
    return list(CONDITION_OPERATORS)


def formula_functions() -> list[str]:
    """Return supported formula functions."""
    return list(FORMULA_FUNCTIONS)

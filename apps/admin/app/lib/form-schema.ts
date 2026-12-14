/**
 * Client-side helpers for the official Form Schema used by the dual-view editor.
 *
 * The admin builder stores forms in ``schema_json`` using builder-side ids
 * (``field-<uuid>``) while the Form Builder Agent emits the official schema with
 * stable ``name`` keys.  This module bridges both shapes:
 *
 * * every imported field gets a builder id,
 * * ``name``/``slug`` is preserved as ``field.slug`` (the client submit key),
 * * condition/formula variable references are rewritten to the builder ids used by
 *   ``ConditionFormulaEditor``.
 */

import type { FormDefinition } from "./mock-forms";
import type {
  ComputedFieldConfig,
  PaymentFieldConfig,
  ProcessField,
  ProcessFieldCondition,
  ProcessFieldType,
} from "./mock-processes";

/** Every type the official schema accepts (aliases included). */
export const OFFICIAL_FIELD_TYPES = [
  "text",
  "textarea",
  "number",
  "tel",
  "email",
  "password",
  "select",
  "radio",
  "checkbox",
  "boolean",
  "date",
  "time",
  "section",
  "group",
  "repeater",
  "file",
  "payment",
  "computed",
] as const;

const OFFICIAL_TYPE_SET = new Set<string>(OFFICIAL_FIELD_TYPES);
const CONTAINER_TYPES = new Set<string>(["section", "group", "repeater"]);

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const newFieldId = () => `field-${crypto.randomUUID()}`;

/** ``group`` is an alias of ``section`` for every consumer of the visual editor. */
export function canonicalFieldType(raw: unknown): ProcessFieldType {
  const type = String(raw ?? "text").toLowerCase();
  if (type === "group") return "section";
  if (OFFICIAL_TYPE_SET.has(type)) return type as ProcessFieldType;
  return "text";
}

function rewriteFormula(
  formula: unknown,
  resolve: (ref: string) => string,
  unknownRefs: Set<string>,
): unknown {
  if (!isRecord(formula) || !Array.isArray(formula.tokens)) return formula;
  return {
    ...formula,
    tokens: formula.tokens.map((token) => {
      if (!isRecord(token) || token.kind !== "variable") return token;
      const ref = String(token.variableId ?? "");
      const mapped = resolve(ref);
      if (!mapped && ref) unknownRefs.add(ref);
      return { ...token, variableId: mapped ?? ref };
    }),
  };
}

function rewriteCondition(
  condition: unknown,
  resolve: (ref: string) => string,
  unknownRefs: Set<string>,
): unknown {
  if (!isRecord(condition)) return condition;
  const key = Array.isArray(condition.clauses) ? "clauses" : "conditions";
  const clauses = Array.isArray(condition[key]) ? (condition[key] as unknown[]) : [];
  return {
    ...condition,
    [key]: clauses.map((clause) => {
      if (!isRecord(clause)) return clause;
      const ref = String(clause.variableId ?? clause.field ?? clause.name ?? "");
      const mapped = resolve(ref);
      if (!mapped && ref) unknownRefs.add(ref);
      return { ...clause, variableId: mapped ?? ref };
    }),
  };
}

export type HydratedFields = {
  fields: ProcessField[];
  ids: Set<string>;
  unknownRefs: Set<string>;
};

/**
 * Convert any official-schema field list into the editor's ``ProcessField`` shape.
 *
 * Missing ids are generated, ``name`` becomes ``slug`` and every condition/formula
 * reference is rewritten from the agent's ``name`` to the generated builder id.
 */
export function hydrateFormFields(rawFields: unknown): HydratedFields {
  const alias = new Map<string, string>();
  const ids = new Set<string>();

  const prepare = (items: unknown): ProcessField[] => {
    if (!Array.isArray(items)) return [];
    const output: ProcessField[] = [];
    for (const item of items) {
      if (!isRecord(item)) continue;
      const rawId = typeof item.id === "string" ? item.id.trim() : "";
      const rawSlug =
        typeof item.slug === "string"
          ? item.slug.trim()
          : typeof item.name === "string"
            ? item.name.trim()
            : "";
      const id = rawId || newFieldId();
      if (rawId) alias.set(rawId, id);
      if (rawSlug) alias.set(rawSlug, id);
      ids.add(id);

      const type = canonicalFieldType(item.type);
      const subFields = Array.isArray(item.subFields)
        ? prepare(item.subFields)
        : undefined;
      const normalized: ProcessField = {
        ...(item as unknown as ProcessField),
        id,
        type,
        label:
          typeof item.label === "string"
            ? item.label
            : rawSlug || "فیلد بدون عنوان",
        required: Boolean(item.required),
        ...(rawSlug ? { slug: rawSlug } : {}),
        ...(Array.isArray(item.options)
          ? {
              options: item.options
                .map((option) =>
                  isRecord(option)
                    ? String(option.label ?? option.value ?? "")
                    : String(option),
                )
                .filter((option) => option.trim().length > 0),
            }
          : {}),
        ...(subFields ? { subFields } : {}),
        ...(typeof item.helpText === "string" ? { helpText: item.helpText } : {}),
      };
      output.push(normalized);
    }
    // ``order`` is optional metadata; when authors provide it, honour it at every
    // level while keeping the original array order for equal/missing values.
    const hasOrder = output.some((field) => Number.isFinite(Number(field.order)));
    if (!hasOrder) return output;
    return output
      .map((field, index) => ({ field, index }))
      .sort((a, b) => {
        const left = Number.isFinite(Number(a.field.order))
          ? Number(a.field.order)
          : Number.MAX_SAFE_INTEGER;
        const right = Number.isFinite(Number(b.field.order))
          ? Number(b.field.order)
          : Number.MAX_SAFE_INTEGER;
        return left - right || a.index - b.index;
      })
      .map((entry) => entry.field);
  };

  const fields = prepare(rawFields);
  const unknownRefs = new Set<string>();

  // Anything referencing a known builder id stays as-is; otherwise a name/slug is
  // mapped to its generated id.
  const resolve = (ref: string): string => {
    if (!ref) return "";
    if (ids.has(ref)) return ref;
    return alias.get(ref) ?? "";
  };

  const visit = (list: ProcessField[]) => {
    for (const field of list) {
      if (field.condition) {
        field.condition = rewriteCondition(
          field.condition,
          resolve,
          unknownRefs,
        ) as ProcessFieldCondition;
      }
      if (field.requiredIf) {
        field.requiredIf = rewriteCondition(
          field.requiredIf,
          resolve,
          unknownRefs,
        ) as ProcessFieldCondition;
      }
      if (field.computed?.formula) {
        field.computed = {
          ...field.computed,
          formula: rewriteFormula(
            field.computed.formula,
            resolve,
            unknownRefs,
          ) as ComputedFieldConfig["formula"],
        };
      }
      if (field.payment?.amountFormula) {
        field.payment = {
          ...field.payment,
          amountFormula: rewriteFormula(
            field.payment.amountFormula,
            resolve,
            unknownRefs,
          ) as PaymentFieldConfig["amountFormula"],
        };
      }
      if (field.subFields?.length) visit(field.subFields);
    }
  };
  visit(fields);

  return { fields, ids, unknownRefs };
}

/** Structural validation for JSON typed into the schema view. */
export function validateImportedFields(
  hydrated: HydratedFields,
): string[] {
  const errors: string[] = [];
  const seen = new Set<string>();

  const visit = (list: ProcessField[], path: string) => {
    list.forEach((field, index) => {
      const label = field.label?.trim() || `فیلد ${index + 1}`;
      const where = path ? `${path} › ${label}` : label;
      if (!field.id) errors.push(`${where}: شناسه فیلد خالی است.`);
      if (seen.has(field.id)) errors.push(`${where}: شناسه تکراری است.`);
      seen.add(field.id);
      if (!OFFICIAL_TYPE_SET.has(field.type)) {
        errors.push(`${where}: نوع «${field.type}» پشتیبانی نمی‌شود.`);
      }
      if (!field.label?.trim()) {
        errors.push(`${where}: عنوان فیلد الزامی است.`);
      }
      if (
        CONTAINER_TYPES.has(field.type) &&
        (!Array.isArray(field.subFields) || field.subFields.length === 0)
      ) {
        errors.push(`${where}: بخش/گروه باید حداقل یک زیرفیلد داشته باشد.`);
      }
      if (
        (field.type === "select" || field.type === "radio") &&
        (!field.options || field.options.length === 0)
      ) {
        errors.push(`${where}: فیلد انتخابی باید گزینه داشته باشد.`);
      }
      if (
        field.type === "computed" &&
        !field.computed?.formula?.tokens?.length
      ) {
        errors.push(`${where}: فیلد محاسبه‌ای باید فرمول داشته باشد.`);
      }
      if (field.subFields?.length) visit(field.subFields, where);
    });
  };

  visit(hydrated.fields, "");
  if (hydrated.fields.length === 0) {
    errors.push("فرم باید حداقل یک فیلد داشته باشد.");
  }
  for (const ref of hydrated.unknownRefs) {
    errors.push(`ارجاع شرط/فرمول به فیلد ناشناخته «${ref}».`);
  }
  return errors;
}

export type ParsedFormJson =
  | { form: FormDefinition; errors: [] }
  | { form: null; errors: string[] };

/**
 * Parse JSON typed in the schema view.  Only a structurally valid form is returned;
 * invalid JSON keeps the caller's last visual state untouched.
 */
export function parseFormJson(
  text: string,
  base: FormDefinition,
): ParsedFormJson {
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch (error) {
    return {
      form: null,
      errors: [
        `JSON نامعتبر است: ${error instanceof Error ? error.message : "خطای ناشناخته"}`,
      ],
    };
  }
  if (!isRecord(parsed)) {
    return { form: null, errors: ["ریشه JSON باید یک شیء باشد."] };
  }
  const hydrated = hydrateFormFields(parsed.fields);
  const errors = validateImportedFields(hydrated);
  if (errors.length) return { form: null, errors };

  return {
    form: {
      ...base,
      ...(parsed as Partial<FormDefinition>),
      fields: hydrated.fields,
    },
    errors: [],
  };
}

/** Pretty JSON با ساختار تمیز و مناسب هوش مصنوعی */
export function serializeFormJson(form: FormDefinition): string {
  const cleanField = (field: ProcessField): Record<string, unknown> => {
    const base: Record<string, unknown> = {
      name: field.slug || field.id,
      label: field.label,
      type: field.type,
      required: Boolean(field.required),
    };

    if (field.helpText) base.helpText = field.helpText;
    if (field.options?.length) base.options = field.options;
    if (field.validation) base.validation = field.validation;
    if (field.unit) base.unit = field.unit;
    if (field.unitCategory) base.unitCategory = field.unitCategory;

    // فیلد کاربر / کارمند
    if (field.type === "user" || field.type === "employee") {
      base.source = "employees";
    }

    // فیلد پرداخت
    if (field.type === "payment" && field.payment) {
      base.payment = {
        gatewaySource: "registered", // انتخاب از درگاه‌های ثبت‌شده
        amountSource: field.payment.amountSource ?? "fixed",
        ...(field.payment.defaultAmount != null
          ? { defaultAmount: field.payment.defaultAmount }
          : {}),
        ...(field.payment.processVariableId
          ? { processVariableId: field.payment.processVariableId }
          : {}),
        ...(field.payment.amountFormula
          ? { amountFormula: field.payment.amountFormula }
          : {}),
      };
    }

    // بخش / جدول تکراری
    if (field.subFields?.length) {
      base.subFields = field.subFields.map(cleanField);
    }
    if (field.type === "repeater") {
      if (field.minRows != null) base.minRows = field.minRows;
      if (field.maxRows != null) base.maxRows = field.maxRows;
    }

    // فایل
    if (field.type === "file") {
      if (field.allowedFileTypes) base.allowedFileTypes = field.allowedFileTypes;
      if (field.maxFileSizeMb != null) base.maxFileSizeMb = field.maxFileSizeMb;
      if (field.minFiles != null) base.minFiles = field.minFiles;
      if (field.maxFiles != null) base.maxFiles = field.maxFiles;
    }

    return base;
  };

  const ordered: Record<string, unknown> = {
    title: form.title,
    code: form.code,
    description: form.description ?? "",
    department: form.department,
    version: form.version,
    formType: form.formType,
    status: form.status,
    submitLabel: form.submitLabel ?? "ارسال",
    helpText: form.helpText ?? form.applicantGuidance ?? "",
    fields: (form.fields ?? []).map(cleanField),
    rules: (form.rules ?? []).map((r) =>
      typeof r === "string" ? { text: r } : { text: r.text }
    ),
  };

  return JSON.stringify(ordered, null, 2);
}

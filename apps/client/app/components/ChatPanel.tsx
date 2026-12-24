"use client";

import React, { Suspense, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  ArrowUp,
  Check,
  Copy,
  Circle,
  Eye,
  EyeOff,
  FileText,
  ClipboardList,
  BookOpen,
  Loader2,
  Paperclip,
  Sparkles,
  X,
} from "lucide-react";
import { useTheme } from "../theme-context";
import JalaliDateField from "./JalaliDateField";
import ProcessStepper from "./ProcessStepper";
import ThemedSelect from "./ThemedSelect";
import {
  type AgentActivity,
  type AgentForm,
  type AgentUser,
  type AgentAttachment,
  type Citation,
  type ChatResponse,
  type ChatIntent,
  type ProcessStepperPayload,
  clearSession,
  getChatSession,
  getApplicantProcess,
  getStoredUser,
  getSubmissions,
  getToken,
  streamChat,
  postChatAttachment,
  postFormSubmit,
  postLogin,
  postLogout,
  postRegister,
  saveSession,
} from "../lib/agent-api";
import {
  isValidNationalId,
  normalizeNationalIdDigits,
  registrationPasswordChecks,
} from "../lib/auth-validation";

type UiMessage = {
  id: string;
  role: "user" | "assistant" | "system";
  text: string;
  form?: AgentForm;
  attachments?: AgentAttachment[];
  /** Behind-the-scenes steps this assistant turn reported. */
  activity?: AgentActivity[];
  citations?: Citation[];
};

/**
 * Shown while a turn is in flight; the exact labels arrive with the reply and
 * are rendered as chips under the assistant bubble.
 */
const BUSY_STAGES = [
  "در حال بررسی درخواست شما…",
  "مرور راهنمای خدمات و فرایندها…",
  "آماده‌سازی پاسخ…",
];

const suggestions = [
  {
    icon: FileText,
    title: "فرم اداری می‌خواهم",
    desc: "فرم موردنظرت را بگو تا پیدا و پر کنم.",
  },
  {
    icon: ClipboardList,
    title: "پیگیری درخواست",
    desc: "وضعیت درخواست‌های قبلی‌ات را ببین.",
  },
  {
    icon: BookOpen,
    title: "راهنمای خدمات",
    desc: "درباره خدمات و مراحل اداری بپرس.",
  },
];

function uid() {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function CopyMessageButton({
  text,
  tone,
}: {
  text: string;
  /** user = حباب سبز | assistant = حباب روشن */
  tone: "user" | "assistant";
}) {
  const [copied, setCopied] = useState(false);

  if (!text.trim()) return null;

  const iconColor =
    tone === "user"
      ? "text-white/90 hover:text-white"
      : "text-[#28443d]/80 hover:text-[#28443d]";

  return (
    <div className="mt-1.5 flex w-full">
      <button
        type="button"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(text);
            setCopied(true);
            window.setTimeout(() => setCopied(false), 2000);
          } catch {
            /* ignore */
          }
        }}
        title={copied ? "کپی شد" : "کپی"}
        aria-label={copied ? "کپی شد" : "کپی"}
        className={`ms-auto inline-flex items-center justify-center rounded-md p-1 transition-colors ${iconColor}`}
      >
        {copied ? (
          <Check className="h-3.5 w-3.5" strokeWidth={2.25} />
        ) : (
          <Copy className="h-3.5 w-3.5" strokeWidth={2.25} />
        )}
      </button>
    </div>
  );
}

function safeHttpUrl(value: string): string | null {
  try {
    const url = new URL(value);
    return url.protocol === "https:" || url.protocol === "http:" ? url.href : null;
  } catch {
    return null;
  }
}

function safeCitationHref(citation: Citation): string | null {
  return citation.url ? safeHttpUrl(citation.url) : null;
}

function citationSourceLabel(citation: Citation): string {
  if (citation.source_type === "web") return "وب";
  if (citation.source_type === "internal_record") return "رکورد داخلی";
  return "دانش داخلی";
}

function renderInlineText(text: string): React.ReactNode[] {
  return text
    .split(/(https?:\/\/[^\s]+|\*\*[^*\n]+\*\*|__[^_\n]+__|`[^`\n]+`|\*[^*\n]+\*)/gi)
    .map((part, index) => {
      if (part.startsWith("**") && part.endsWith("**")) {
        return <strong key={`bold-${index}`}>{part.slice(2, -2)}</strong>;
      }
      if (part.startsWith("__") && part.endsWith("__")) {
        return <strong key={`bold-${index}`}>{part.slice(2, -2)}</strong>;
      }
      if (part.startsWith("`") && part.endsWith("`")) {
        return (
          <code key={`code-${index}`} className="break-all rounded bg-current/10 px-1">
            {part.slice(1, -1)}
          </code>
        );
      }
      if (part.startsWith("*") && part.endsWith("*")) {
        return <em key={`italic-${index}`}>{part.slice(1, -1)}</em>;
      }
      if (!/^https?:\/\//i.test(part)) return part;
      const trailing = part.match(/[.,!?،؛:)\]]+$/u)?.[0] ?? "";
      const rawUrl = trailing ? part.slice(0, -trailing.length) : part;
      const href = safeHttpUrl(rawUrl);
      if (!href) return part;
      return (
        <React.Fragment key={`link-${index}`}>
          <a href={href} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">
            {rawUrl}
          </a>
          {trailing}
        </React.Fragment>
      );
    });
}

function isMarkdownTableRow(line: string): boolean {
  const trimmed = line.trim();
  return trimmed.startsWith("|") && trimmed.endsWith("|");
}

function markdownTableCells(line: string): string[] {
  return line.trim().slice(1, -1).split("|").map((cell) => cell.trim());
}

function AssistantText({ text }: { text: string }) {
  const lines = text.split(/\r?\n/);
  const lineAt = (lineIndex: number) => lines[lineIndex] ?? "";
  const blocks: React.ReactNode[] = [];
  let index = 0;

  while (index < lines.length) {
    const line = lineAt(index);
    if (!line.trim()) {
      index += 1;
      continue;
    }

    const heading = line.match(/^(#{1,3})\s+(.+)$/);
    if (heading) {
      const Heading = (heading[1]?.length ?? 1) === 1 ? "h2" : "h3";
      blocks.push(
        <Heading key={`heading-${index}`} className="min-w-0 break-words font-bold leading-6 [overflow-wrap:anywhere]">
          {renderInlineText(heading[2] ?? "")}
        </Heading>,
      );
      index += 1;
      continue;
    }

    if (isMarkdownTableRow(line)) {
      const rows: string[][] = [];
      while (index < lines.length && isMarkdownTableRow(lineAt(index))) {
        const cells = markdownTableCells(lineAt(index));
        const separator = cells.every((cell) => /^:?-{3,}:?$/.test(cell));
        if (!separator) rows.push(cells);
        index += 1;
      }
      const header = rows[0];
      if (header) {
        blocks.push(
          <div key={`table-${index}`} className="min-w-0 max-w-full overflow-x-auto">
            <table className="w-full border-collapse text-right text-xs">
              <thead>
                <tr>
                  {header.map((cell, cellIndex) => (
                    <th key={cellIndex} className="border px-2 py-1 font-bold">
                      {renderInlineText(cell)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.slice(1).map((row, rowIndex) => (
                  <tr key={rowIndex}>
                    {header.map((_, cellIndex) => (
                      <td key={cellIndex} className="border px-2 py-1 align-top">
                        {renderInlineText(row[cellIndex] ?? "")}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>,
        );
      }
      continue;
    }

    const listItem = line.match(/^\s*(?:[-*•]\s+|\d+[.)]\s+)(.+)$/);
    if (listItem) {
      const ordered = /^\s*\d+[.)]\s+/.test(line);
      const items: string[] = [];
      while (index < lines.length) {
        const currentLine = lineAt(index);
        const match = currentLine.match(/^\s*(?:[-*•]\s+|\d+[.)]\s+)(.+)$/);
        if (!match || ordered !== /^\s*\d+[.)]\s+/.test(currentLine)) break;
        items.push(match[1] ?? "");
        index += 1;
      }
      const List = ordered ? "ol" : "ul";
      blocks.push(
        <List
          key={`list-${index}`}
          className={`${ordered ? "list-decimal" : "list-disc"} list-inside space-y-1 break-words`}
        >
          {items.map((item, itemIndex) => (
            <li key={itemIndex} className="[overflow-wrap:anywhere]">
              {renderInlineText(item)}
            </li>
          ))}
        </List>,
      );
      continue;
    }

    const paragraph = [line];
    index += 1;
    while (
      index < lines.length &&
      lineAt(index).trim() &&
      !/^(#{1,3})\s+/.test(lineAt(index)) &&
      !isMarkdownTableRow(lineAt(index)) &&
      !/^\s*(?:[-*•]\s+|\d+[.)]\s+)/.test(lineAt(index))
    ) {
      paragraph.push(lineAt(index));
      index += 1;
    }
    blocks.push(
      <p key={`paragraph-${index}`} className="whitespace-pre-wrap">
        {renderInlineText(paragraph.join("\n"))}
      </p>,
    );
  }

  return (
    <div className="min-w-0 max-w-full space-y-2 break-words whitespace-normal [overflow-wrap:anywhere]">
      {blocks}
    </div>
  );
}

function applyFormAction(stepper: ProcessStepperPayload, action: NonNullable<ChatResponse["action"]>): ProcessStepperPayload {
  if (action.action !== "OPEN_AND_FILL_FORM") return stepper;
  const aliases: Record<string, string[]> = {
    applicant_name: ["applicant_name", "employee_name", "full_name", "name"],
    employee_name: ["applicant_name", "employee_name", "full_name", "name"],
    employee_id: ["employee_id", "employeeId", "national_id"],
    start_date: ["start_date", "startDate", "from_date", "leave_start"],
    end_date: ["end_date", "endDate", "to_date", "leave_end"],
    duration_days: ["duration_days", "durationDays", "days", "leave_days", "duration"],
  };

  return {
    ...stepper,
    steps: stepper.steps.map((step) => ({
      ...step,
      forms: step.forms.map((form) => {
        if (form.form_id !== action.form_id) return form;
        const prefill: Record<string, unknown> = { ...(form.prefill ?? {}) };
        for (const field of form.fields ?? []) {
          const fieldName = field.slug || field.id;
          if (!fieldName) continue;
          const canonical = Object.entries(aliases).find(([, names]) =>
            names.includes(fieldName),
          )?.[0];
          const value = canonical ? action.fields[canonical] ?? action.fields[fieldName] : action.fields[fieldName];
          if (value !== undefined && value !== null) prefill[fieldName] = value;
        }
        return { ...form, prefill };
      }),
    })),
  };
}

/** Mirrors the server limits so the composer fails fast before uploading. */
const MAX_ATTACHMENTS = 3;
const MAX_FILE_BYTES = 20 * 1024 * 1024;
const MAX_COMPOSER_HEIGHT = 176;
const ATTACHMENT_ACCEPT = ".pdf,.docx,.doc,.txt,.md,.png,.jpg,.jpeg,.webp";

/** Tehran is UTC+3:30 all year (Iran dropped DST in 2022). */
const TEHRAN_OFFSET_MS = (3 * 60 + 30) * 60_000;

/** ``YYYY-MM-DD`` of the Tehran calendar day an ISO timestamp belongs to. */
function tehranDay(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const value = new Date(iso);
  if (Number.isNaN(value.getTime())) return null;
  return new Date(value.getTime() + TEHRAN_OFFSET_MS).toISOString().slice(0, 10);
}

/**
 * Best-effort one-request-per-day check. The server enforces the rule too; this
 * only lets the inline form show the limit before a doomed submit.
 */
async function submittedToday(): Promise<boolean> {
  if (!getToken()) return false;
  try {
    const data = await getSubmissions(5);
    const today = tehranDay(new Date().toISOString());
    return data.submissions.some((item) => tehranDay(item.created_at) === today);
  } catch {
    return false;
  }
}

function InlineAgentForm({
  form,
  isDarkMode,
  busy,
  error,
  onClose,
  onSubmit,
  onLink,
}: {
  form: AgentForm;
  isDarkMode: boolean;
  busy: boolean;
  error: string;
  onClose: () => void;
  onSubmit: (values: Record<string, string>) => void;
  onLink: (action: string) => void;
}) {
  const [values, setValues] = useState<Record<string, string>>(form.prefill ?? {});
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [visiblePasswords, setVisiblePasswords] = useState<Record<string, boolean>>(
    {},
  );

  const fieldCls = isDarkMode
    ? "border-white/10 bg-white/[0.06] text-white placeholder:text-white/35"
    : "border-[#d5dad4] bg-white text-[#28443d] placeholder:text-[#8c9587]";
  const errorBorder = "border-rose-500 focus:border-rose-500";
  const muted = isDarkMode ? "text-white/55" : "text-[#68766c]";
  /** Native dropdown lists ignore the closed select's classes; force readable colors. */
  const optionStyle = {
    background: isDarkMode ? "#17332f" : "#ffffff",
    color: isDarkMode ? "#ffffff" : "#28443d",
  };

  const validate = () => {
    const errs: Record<string, string> = {};
    for (const f of form.fields) {
      const rawValue = values[f.name] ?? "";
      const val = (
        f.name === "national_id" && form.form_id === "register"
          ? normalizeNationalIdDigits(rawValue)
          : rawValue
      ).trim();
      const checked = values[f.name] === "true";

      if (f.type === "checkbox") {
        if (f.required && !checked)
          errs[f.name] = "برای ادامه باید این مورد را تأیید کنید";
        continue;
      }
      if (f.required && !val) {
        errs[f.name] = "این فیلد نمی‌تواند خالی باشد";
        continue;
      }
      if (!val) continue;

      if (form.form_id === "register" && f.name === "national_id") {
        if (!isValidNationalId(val)) {
          errs[f.name] = "کد ملی باید دقیقاً ۱۰ رقم فارسی یا انگلیسی باشد.";
        }
        continue;
      }

      if (form.form_id === "register" && f.name === "password") {
        if (registrationPasswordChecks(rawValue).some((check) => !check.passed)) {
          errs[f.name] =
            "رمز عبور باید حداقل ۸ نویسه و شامل حرف، عدد و نماد باشد.";
        }
        continue;
      }

      if (form.form_id === "register" && f.name === "password_confirm") {
        if (rawValue !== values.password) {
          errs[f.name] = "تکرار رمز عبور با رمز عبور یکسان نیست.";
        }
        continue;
      }

      if (f.type === "number") {
        const num = Number(val);
        if (Number.isNaN(num)) {
          errs[f.name] = "مقدار واردشده باید عدد باشد";
          continue;
        }
        if (f.minValue !== undefined && num < f.minValue) {
          errs[f.name] = `حداقل مقدار مجاز ${f.minValue} است`;
          continue;
        }
        if (f.maxValue !== undefined && num > f.maxValue) {
          errs[f.name] = `حداکثر مقدار مجاز ${f.maxValue} است`;
          continue;
        }
      }

      if (f.pattern && !(form.form_id === "register" && f.name === "national_id")) {
        try {
          if (!new RegExp(f.pattern).test(val)) {
            errs[f.name] = "مقدار واردشده معتبر نیست";
            continue;
          }
        } catch {
          /* ignore bad pattern */
        }
      }
      if (f.minLength && val.length < f.minLength) {
        errs[f.name] = `حداقل ${f.minLength} کاراکتر لازم است`;
        continue;
      }
      if (f.maxLength && val.length > f.maxLength) {
        errs[f.name] = `حداکثر ${f.maxLength} کاراکتر مجاز است`;
      }
    }
    setFieldErrors(errs);
    return Object.keys(errs).length === 0;
  };

  const inputClass = (name: string) =>
    `mt-1 w-full rounded-xl border px-3 py-2 text-xs outline-none ${fieldErrors[name] ? errorBorder : `focus:border-[#15554f] ${fieldCls}`
    }`;

  return (
    <form
      noValidate
      className="mt-2 w-full space-y-2.5 text-right"
      onSubmit={(e) => {
        e.preventDefault();
        if (!validate()) return;
        onSubmit(values);
      }}
    >
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-bold">{form.title}</p>
        <button
          type="button"
          onClick={onClose}
          disabled={busy}
          aria-label="بستن فرم"
          title="بستن فرم"
          className={`inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[0.7rem] transition-colors hover:bg-black/5 disabled:opacity-50 ${muted}`}
        >
          <X className="h-4 w-4" />
          بستن
        </button>
      </div>

      {form.fields.map((f) => {
        // A date picker is a button, so it must not be nested inside a <label>.
        const Shell = f.type === "date" ? "div" : "label";
        return (
          <Shell key={f.name} className={`block text-[0.7rem] font-semibold ${muted}`}>
            {f.label}
            {f.required ? " *" : ""}

            {f.type === "checkbox" ? (
              <span className="mt-1 flex items-start gap-2">
                <input
                  type="checkbox"
                  checked={values[f.name] === "true"}
                  onChange={(e) => {
                    const checked = e.target.checked ? "true" : "";
                    setValues((v) => ({ ...v, [f.name]: checked }));
                    setFieldErrors((er) => {
                      const next = { ...er };
                      delete next[f.name];
                      return next;
                    });
                  }}
                  className="mt-0.5 h-3.5 w-3.5 accent-[#15554f]"
                />
                <span className="text-[0.65rem] leading-5">
                  {f.placeholder ?? "برای ادامه، این مورد را تأیید کنید."}
                </span>
              </span>
            ) : f.type === "select" && f.options ? (
              <ThemedSelect
                value={values[f.name] ?? ""}
                onChange={(e) => {
                  setValues((v) => ({ ...v, [f.name]: e.target.value }));
                  setFieldErrors((er) => {
                    const next = { ...er };
                    delete next[f.name];
                    return next;
                  });
                }}
                className={`${inputClass(f.name)} pl-9`}
                arrowClassName={`left-3 ${muted}`}
                wrapperClassName="block w-full"
              >
                <option value="" style={optionStyle}>
                  انتخاب کنید
                </option>
                {f.options.map((opt) => (
                  <option key={opt} value={opt} style={optionStyle}>
                    {opt}
                  </option>
                ))}
              </ThemedSelect>
            ) : f.type === "textarea" ? (
              <textarea
                rows={3}
                placeholder={f.placeholder}
                value={values[f.name] ?? ""}
                onChange={(e) => {
                  setValues((v) => ({ ...v, [f.name]: e.target.value }));
                  setFieldErrors((er) => {
                    const next = { ...er };
                    delete next[f.name];
                    return next;
                  });
                }}
                className={`${inputClass(f.name)} resize-y`}
              />
            ) : f.type === "password" ? (
              <span className="relative block">
                <input
                  type={visiblePasswords[f.name] ? "text" : "password"}
                  placeholder={f.placeholder}
                  value={values[f.name] ?? ""}
                  onChange={(e) => {
                    setValues((v) => ({ ...v, [f.name]: e.target.value }));
                    setFieldErrors((er) => {
                      const next = { ...er };
                      delete next[f.name];
                      return next;
                    });
                  }}
                  className={`${inputClass(f.name)} pl-10`}
                  dir="ltr"
                />
                <button
                  type="button"
                  onClick={() =>
                    setVisiblePasswords((prev) => ({
                      ...prev,
                      [f.name]: !prev[f.name],
                    }))
                  }
                  aria-label={
                    visiblePasswords[f.name]
                      ? "پنهان کردن گذرواژه"
                      : "نمایش گذرواژه"
                  }
                  title={
                    visiblePasswords[f.name]
                      ? "پنهان کردن گذرواژه"
                      : "نمایش گذرواژه"
                  }
                  className={`absolute left-2 top-1/2 -translate-y-1/2 rounded-md p-1 transition-colors hover:opacity-70 ${muted}`}
                >
                  {visiblePasswords[f.name] ? (
                    <EyeOff className="h-3.5 w-3.5" />
                  ) : (
                    <Eye className="h-3.5 w-3.5" />
                  )}
                </button>
              </span>
            ) : f.type === "date" ? (
              <span className="mt-1 block">
                <JalaliDateField
                  value={values[f.name] ?? ""}
                  onChange={(next) => {
                    setValues((v) => ({ ...v, [f.name]: next }));
                    setFieldErrors((er) => {
                      const nextErrors = { ...er };
                      delete nextErrors[f.name];
                      return nextErrors;
                    });
                  }}
                  invalid={Boolean(fieldErrors[f.name])}
                  placeholder={f.placeholder ?? "انتخاب تاریخ شمسی"}
                />
              </span>
            ) : (
              <input
                type={f.type === "number" ? "number" : "text"}
                inputMode={
                  f.type === "number" || f.name === "national_id"
                    ? "numeric"
                    : undefined
                }
                min={f.type === "number" ? f.minValue : undefined}
                max={f.type === "number" ? f.maxValue : undefined}
                minLength={f.type === "number" ? undefined : f.minLength}
                maxLength={f.type === "number" ? undefined : f.maxLength}
                placeholder={f.placeholder}
                value={values[f.name] ?? ""}
                onChange={(e) => {
                  setValues((v) => ({ ...v, [f.name]: e.target.value }));
                  setFieldErrors((er) => {
                    const next = { ...er };
                    delete next[f.name];
                    return next;
                  });
                }}
                className={inputClass(f.name)}
                dir={
                  f.name === "mobile" || f.name === "national_id" || f.type === "number"
                    ? "ltr"
                    : "rtl"
                }
              />
            )}

            {fieldErrors[f.name] && (
              <span className="mt-1 block text-[0.65rem] font-medium text-rose-500">
                {fieldErrors[f.name]}
              </span>
            )}
            {f.helpText && !fieldErrors[f.name] && (
              <span className={`mt-1 block text-[0.6rem] ${muted}`}>
                {f.helpText}
              </span>
            )}
            {form.form_id === "register" && f.name === "password" && (
              <ul
                aria-live="polite"
                className="mt-1.5 space-y-1 text-[0.62rem]"
                dir="rtl"
              >
                {registrationPasswordChecks(values.password ?? "").map((check) => (
                  <li
                    key={check.key}
                    className={`flex items-center gap-1 ${check.passed ? "text-emerald-600" : muted
                      }`}
                  >
                    {check.passed ? (
                      <Check aria-hidden className="h-3 w-3" />
                    ) : (
                      <Circle aria-hidden className="h-2.5 w-2.5" />
                    )}
                    {check.label}
                  </li>
                ))}
              </ul>
            )}
          </Shell>
        );
      })}

      {error && (
        <p className="rounded-lg border border-rose-500/25 bg-rose-500/10 px-2 py-1.5 text-[0.7rem] text-rose-600">
          {error}
        </p>
      )}

      <div className="flex items-center gap-2 pt-1">
        <button
          type="button"
          onClick={onClose}
          disabled={busy}
          className={`inline-flex shrink-0 items-center justify-center gap-1 rounded-xl border px-3 py-2 text-xs font-semibold transition-colors disabled:opacity-50 ${isDarkMode
            ? "border-white/15 hover:bg-white/10"
            : "border-[#d5dad4] hover:bg-[#edf0eb]"
            }`}
        >
          <X className="h-3.5 w-3.5" />
          انصراف
        </button>
        <button
          type="submit"
          disabled={busy}
          className="inline-flex min-w-0 flex-1 items-center justify-center gap-1.5 rounded-xl bg-[#15554f] px-3 py-2 text-xs font-semibold text-white hover:bg-[#246b61] disabled:opacity-60"
        >
          {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : null}
          {form.submit_label}
        </button>
      </div>

      {form.footer_links?.map((link) => (
        <button
          key={link.action}
          type="button"
          onClick={() => onLink(link.action)}
          className={`block w-full text-center text-[0.7rem] underline-offset-2 hover:underline ${muted}`}
        >
          {link.label}
        </button>
      ))}
    </form>
  );
}
function ChatPanelInner() {
  const { isDarkMode } = useTheme();
  const params = useSearchParams();
  const continueId = params.get("continue");

  const [text, setText] = useState("");
  const [messages, setMessages] = useState<UiMessage[]>([]);
  const [user, setUser] = useState<AgentUser | null>(null);
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState("");
  const [pendingAfterAuth, setPendingAfterAuth] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [attachments, setAttachments] = useState<AgentAttachment[]>([]);
  const [uploading, setUploading] = useState(false);
  const [fileError, setFileError] = useState("");
  const [stepper, setStepper] = useState<ProcessStepperPayload | null>(null);
  const [sideForm, setSideForm] = useState<AgentForm | null>(null);
  const [mobileTab, setMobileTab] = useState<"chat" | "form">("chat");
  const [busyStage, setBusyStage] = useState(0);
  const [liveActivities, setLiveActivities] = useState<AgentActivity[]>([]);
  const bottomRef = useRef<HTMLDivElement>(null);
  const messagesScrollRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const composerRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const composer = composerRef.current;
    if (!composer) return;

    const resizeComposer = () => {
      composer.style.height = "auto";
      const height = Math.min(composer.scrollHeight, MAX_COMPOSER_HEIGHT);
      composer.style.height = `${height}px`;
      composer.style.overflowY =
        composer.scrollHeight > MAX_COMPOSER_HEIGHT ? "auto" : "hidden";
    };

    resizeComposer();
    window.addEventListener("resize", resizeComposer);
    return () => window.removeEventListener("resize", resizeComposer);
  }, [text]);

  useEffect(() => {
    setUser(getStoredUser());
  }, []);

  /**
   * Runs right after a successful chat login/register: stores the 15-minute token
   * and routes the account by role — applicants stay in the chat, employees and
   * admins are offered (and then given) the admin panel.
   */
  const applySession = (
    data: { message: string; token: string; user: AgentUser; expires_at?: string },
  ) => {
    saveSession(data.token, data.user, data.expires_at);
    setUser(data.user);
    // همه نقش‌ها، از جمله مدیران و کارشناسان، پس از ورود در همین گفتگو می‌مانند.
    // تغییر صفحه فقط توسط کاربر انجام می‌شود.
    return;
  };

  // «ادامه گفتگو» از صفحه تاریخچه: پیام‌ها را از سرور بازیابی می‌کنیم.
  useEffect(() => {
    setSessionId(null);
    setMessages([]);
    setStepper(null);
    setSideForm(null);
    if (!continueId) {
      setText("");
      setAttachments([]);
      setFileError("");
      setPendingAfterAuth(null);
      return;
    }
    let cancelled = false;

    const restore = async () => {
      if (!getToken()) {
        setMessages((prev) => [
          ...prev,
          {
            id: uid(),
            role: "assistant",
            text: "برای مشاهده گفتگوهای قبلی ابتدا وارد حساب کاربری شوید.",
          },
        ]);
        return;
      }
      try {
        const data = await getChatSession(continueId);
        if (cancelled) return;

        const restored: UiMessage[] = data.messages
          .filter(
            (m) =>
              (m.content ?? "").trim() || (m.attachments?.length ?? 0) > 0,
          )
          .map((m) => ({
            id: m.id,
            role: m.role === "user" ? "user" : "assistant",
            text: m.content,
            attachments: m.attachments ?? [],
            activity: m.activity ?? undefined,
            citations: m.citations ?? undefined,
          }));

        const latestFormMessage = [...data.messages]
          .reverse()
          .find((m) => m.stepper || m.process_id);
        if (latestFormMessage?.stepper) {
          setStepper(latestFormMessage.stepper);
        } else if (latestFormMessage?.process_id) {
          const processData = await getApplicantProcess(latestFormMessage.process_id);
          setStepper(processData.process);
        }
        if (cancelled) return;
        setSessionId(data.session_id);
        setMessages(restored);
      } catch (e) {
        if (cancelled) return;
        setMessages((prev) => [
          ...prev,
          {
            id: uid(),
            role: "assistant",
            text:
              e instanceof Error ? e.message : "بارگذاری گفتگو ناموفق بود.",
          },
        ]);
      }
    };

    void restore();
    return () => {
      cancelled = true;
    };
  }, [continueId]);

  useEffect(() => {
    const container = messagesScrollRef.current;
    if (!container) return;
    container.scrollTo({ top: container.scrollHeight, behavior: "smooth" });
  }, [messages, busy]);

  // Keeps the "working…" line moving so long DB lookups feel alive.
  useEffect(() => {
    if (!busy) {
      setBusyStage(0);
      return;
    }
    const timer = window.setInterval(
      () => setBusyStage((stage) => (stage + 1) % BUSY_STAGES.length),
      1600,
    );
    return () => window.clearInterval(timer);
  }, [busy]);

  const t = isDarkMode
    ? {
      sub: "text-white/55",
      boxOuter: "border-white/10",
      boxOuterBg: "rgba(25,54,50,0.92)",
      banner: "text-white/75",
      boxInnerBg: "#102623",
      chip: "border-white/10 bg-white/[0.04] text-white/75 hover:bg-white/10",
      attachment: "border-white/20 bg-white/[0.08] text-white/80",
      card: "border-white/10",
      cardBg: "rgba(25,54,50,0.82)",
      cardDesc: "text-white/55",
      iconColor: "text-white",
      bubbleUser: "bg-[#15554f] text-white",
      bubbleBot: "border-white/10 bg-white/[0.06] text-white",
    }
    : {
      sub: "text-[#68766c]",
      boxOuter: "border-[#d5dad4]",
      boxOuterBg: "rgba(237,240,235,0.96)",
      banner: "text-[#40584e]",
      boxInnerBg: "#ffffff",
      chip: "border-[#d5dad4] bg-white/80 text-[#40584e] hover:bg-[#edf0eb]",
      attachment: "border-[#d5dad4] bg-[#f6f7f4] text-[#40584e]",
      card: "border-[#d5dad4]",
      cardBg: "rgba(255,255,255,0.82)",
      cardDesc: "text-[#68766c]",
      iconColor: "text-[#15554f]",
      bubbleUser: "bg-[#15554f] text-white",
      bubbleBot: "border-[#d5dad4] bg-white text-[#28443d]",
    };

  const append = (msg: Omit<UiMessage, "id">) =>
    setMessages((prev) => [...prev, { ...msg, id: uid() }]);

  /**
   * Drops the submitted form from the whole conversation (so it can never be sent
   * twice) and labels the first copy with the server response.
   */
  const clearFormOnMessage = (formId: string, newText: string) => {
    if (sideForm?.form_id === formId) setSideForm(null);
    setMessages((prev) => {
      let labelled = false;
      return prev.map((msg) => {
        if (msg.form?.form_id !== formId) return msg;
        if (labelled) return { ...msg, form: undefined };
        labelled = true;
        return { ...msg, form: undefined, text: newText };
      });
    });
  };

  const sendToAgent = async (
    message: string,
    intent?: ChatIntent,
    attachmentIds: string[] = [],
  ) => {
    setBusy(true);
    setFormError("");
    try {
      setLiveActivities([]);
      const data = await streamChat(
        message,
        intent,
        sessionId ?? undefined,
        (activity) => setLiveActivities((current) =>
          current.some((item) => item.key === activity.key)
            ? current
            : [...current, activity],
        ),
        attachmentIds,
      );
      if (data.session_id) setSessionId(data.session_id);

      if (data.status === "auth_required" && data.form) {
        if (!["login", "register"].includes(data.form.form_id)) {
          append({
            role: "assistant",
            text: "فرم مستقل باز نمی‌شود؛ لطفاً نام فرایند مربوط را مشخص کنید.",
          });
          return;
        }
        const isAuthFormIntent =
          data.intent === "auth_login" || data.intent === "auth_register";
        if (!intent && !isAuthFormIntent && message.trim()) {
          setPendingAfterAuth(message);
        } else if (isAuthFormIntent) {
          setPendingAfterAuth(null);
        }
        append({
          role: "assistant",
          text: data.message,
        });
        setSideForm(data.form);
        setStepper(null);
        return;
      }

      if (data.status === "ok") {
        if (data.user) setUser(data.user);
        append({
          role: "assistant",
          text: data.message,
          activity: data.activity,
          citations: data.citations,
        });
        if (data.form && ["login", "register"].includes(data.form.form_id)) {
          setSideForm(data.form);
          setStepper(null);
        } else if (data.form) {
          append({
            role: "assistant",
            text: "فرم مستقل باز نمی‌شود؛ لطفاً نام فرایند مربوط را مشخص کنید.",
          });
        }
        // The agent only sends this after the applicant confirmed the process.
        if (data.stepper) {
          setSideForm(null);
          setStepper(data.action ? applyFormAction(data.stepper, data.action) : data.stepper);
        }
        return;
      }

      append({
        role: "assistant",
        text: data.message || "خطای نامشخص از سرور.",
      });
    } catch (e) {
      const msg =
        e instanceof Error ? e.message : "ارتباط با سرور Agent برقرار نشد.";
      append({
        role: "assistant",
        text: `${msg} — مطمئن شو سرور پایتون روی پورت 8000 روشن است.`,
      });
    } finally {
      setBusy(false);
      setLiveActivities([]);
      window.requestAnimationFrame(() => composerRef.current?.focus());
    }
  };

  const handleSend = async () => {
    const msg = text.trim();
    if (busy || uploading) return;
    if (!msg && attachments.length === 0) return;
    const files = attachments;
    setText("");
    setAttachments([]);
    setFileError("");
    append({ role: "user", text: msg, attachments: files });
    await sendToAgent(
      msg,
      undefined,
      files.map((file) => file.id),
    );
  };

  /** Uploads the picked files one by one; only the returned ids travel with the turn. */
  const handleFiles = async (files: FileList | null) => {
    if (!files?.length) return;
    setFileError("");
    if (!getToken()) {
      setFileError("برای پیوست فایل ابتدا وارد حساب کاربری شوید.");
      return;
    }
    const room = MAX_ATTACHMENTS - attachments.length;
    if (room <= 0) {
      setFileError(`حداکثر ${MAX_ATTACHMENTS} فایل در هر پیام مجاز است.`);
      return;
    }
    const picked = Array.from(files).slice(0, room);
    setUploading(true);
    try {
      for (const file of picked) {
        if (file.size > MAX_FILE_BYTES) {
          setFileError(`حجم فایل «${file.name}» بیش از ۲۰ مگابایت است.`);
          continue;
        }
        try {
          const attachment = await postChatAttachment(file);
          setAttachments((prev) =>
            prev.length >= MAX_ATTACHMENTS ? prev : [...prev, attachment],
          );
        } catch (e) {
          setFileError(
            e instanceof Error ? e.message : "بارگذاری فایل ناموفق بود.",
          );
        }
      }
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleFormSubmit = async (
    form: AgentForm,
    values: Record<string, string>,
  ) => {
    setBusy(true);
    setFormError("");
    try {
      if (form.form_id === "login") {
        const data = await postLogin(values.mobile ?? "", values.password ?? "");
        setSideForm(null);
        append({ role: "assistant", text: data.message });
        const pending = pendingAfterAuth;
        setPendingAfterAuth(null);
        applySession(data);
        if (pending) {
          append({ role: "user", text: pending });
          await sendToAgent(pending);
        }
      } else if (form.form_id === "register") {
        const data = await postRegister({
          full_name: values.full_name ?? "",
          username: values.username ?? "",
          national_id: values.national_id ?? "",
          mobile: values.mobile ?? "",
          password: values.password ?? "",
          password_confirm: values.password_confirm ?? "",
        });
        setSideForm(null);
        append({ role: "assistant", text: data.message });
        const pending = pendingAfterAuth;
        setPendingAfterAuth(null);
        applySession(data);
        if (pending) {
          append({ role: "user", text: pending });
          await sendToAgent(pending);
        }
      } else {
        // The server enforces this too; checking first avoids a pointless submit.
        if (await submittedToday()) {
          setFormError(
            "شما امروز یک درخواست ثبت کرده‌اید؛ هر کاربر در هر روز فقط می‌تواند یک درخواست ثبت کند.",
          );
          return;
        }
        const data = await postFormSubmit(form.form_id, values, sessionId);
        clearFormOnMessage(form.form_id, data.message);
      }
    } catch (e) {
      setFormError(e instanceof Error ? e.message : "خطا در ارسال فرم");
    } finally {
      setBusy(false);
    }
  };

  const handleFormLink = async (action: string) => {
    if (action === "show_register") await sendToAgent("ثبت‌نام", "register");
    else if (action === "show_login") await sendToAgent("ورود", "login");
  };

  const closeSideForm = () => {
    if (!sideForm) return;
    const message = `فرم «${sideForm.title}» را بستم.`;
    setSideForm(null);
    setFormError("");
    setPendingAfterAuth(null);
    append({ role: "user", text: message });
    void sendToAgent(message, "close_form");
  };

  const closeStepper = () => {
    if (!stepper) return;
    const message = `فرایند «${stepper.title}» را بستم.`;
    setStepper(null);
    append({ role: "user", text: message });
    void sendToAgent(message, "close_form");
  };

  const handleLogout = () => {
    void postLogout();
    clearSession();
    setUser(null);
    setSessionId(null);
    setMessages([]);
    setPendingAfterAuth(null);
  };

  const inChat = messages.length > 0;
  const formPanelOpen = Boolean(stepper || sideForm);
  const fullChat = inChat && !formPanelOpen;
  const landingPage = !inChat && !formPanelOpen;

  useEffect(() => {
    setMobileTab(formPanelOpen ? "form" : "chat");
  }, [formPanelOpen]);

  return (
    <div
      dir="rtl"
      className={`mx-auto min-w-0 w-full ${landingPage
        ? "relative min-h-full overflow-y-auto overscroll-contain pt-4 pb-6 sm:pt-0"
        : "relative h-full min-h-0 overflow-hidden"
        } ${formPanelOpen
          ? "[direction:ltr] flex flex-col gap-0 px-0 py-0 xl:grid xl:grid-cols-[minmax(0,30rem)_minmax(0,1fr)] xl:grid-rows-[auto_minmax(0,1fr)] [&>*]:[direction:rtl]"
          : `flex flex-col py-0 ${fullChat ? "max-w-none px-0" : "px-4 max-w-[36rem]"}`
        }`}
    >
      {(inChat || formPanelOpen) && (
        <header
          className={`order-0 z-20 mx-auto mt-2 mb-2 flex w-[calc(100%-2rem)] max-w-[52rem] min-w-0 shrink-0 flex-col gap-2 rounded-2xl border px-4 py-3 shadow-[0_4px_14px_rgba(40,68,61,0.08)] sm:flex-row sm:items-center sm:justify-between sm:px-6 ${formPanelOpen ? "xl:col-start-2 xl:row-start-1" : ""
            } ${isDarkMode
              ? "border-white/10 bg-[#122925] text-white shadow-[0_4px_14px_rgba(0,0,0,0.16)]"
              : "border-[#dfe4dc] bg-white text-[#28443d]"
            }`}
        >
          <h1 className="min-w-0 break-words text-sm font-bold leading-6 [overflow-wrap:anywhere] sm:text-base">
            {formPanelOpen ? "میز خدمت هوشمند" : "سلام، امروز چطوری می‌تونم کمکتون کنم؟"}
          </h1>
          {user && (
            <div className="flex min-w-0 flex-wrap items-center justify-between gap-x-4 gap-y-2 text-xs sm:shrink-0 sm:justify-end">
              <span className="min-w-0 break-words [overflow-wrap:anywhere]">
                وارد شده: {user.full_name}{" "}
                <bdi dir="ltr">({user.mobile})</bdi>
              </span>
              <button
                type="button"
                onClick={handleLogout}
                className="shrink-0 rounded-lg border border-current/20 px-3 py-1.5 font-semibold transition-colors hover:bg-black/5 dark:hover:bg-white/10"
              >
                خروج
              </button>
            </div>
          )}
        </header>
      )}
      {formPanelOpen && (
        <div
          role="tablist"
          aria-label="نمایش فرم یا گفتگو"
          className={`mx-4 mt-2 grid shrink-0 grid-cols-2 rounded-xl border p-1 xl:hidden ${isDarkMode
            ? "border-white/10 bg-white/[0.04]"
            : "border-[#d5dad4] bg-white/70"
            }`}
        >
          <button
            type="button"
            role="tab"
            id="mobile-chat-tab"
            aria-selected={mobileTab === "chat"}
            aria-controls="mobile-chat-panel"
            onClick={() => setMobileTab("chat")}
            className={`rounded-lg px-3 py-2 text-sm font-semibold transition-colors ${mobileTab === "chat"
              ? "bg-[#15554f] text-white shadow-sm"
              : t.sub
              }`}
          >
            گفتگو
          </button>
          <button
            type="button"
            role="tab"
            id="mobile-form-tab"
            aria-selected={mobileTab === "form"}
            aria-controls="mobile-form-panel"
            onClick={() => setMobileTab("form")}
            className={`rounded-lg px-3 py-2 text-sm font-semibold transition-colors ${mobileTab === "form"
              ? "bg-[#15554f] text-white shadow-sm"
              : t.sub
              }`}
          >
            فرم
          </button>
        </div>
      )}
      <div
        id={formPanelOpen ? "mobile-chat-panel" : undefined}
        role={formPanelOpen ? "tabpanel" : undefined}
        aria-labelledby={formPanelOpen ? "mobile-chat-tab" : undefined}
        className={`order-2 flex min-h-0 min-w-0 w-full flex-col ${formPanelOpen
          ? `flex-1 xl:col-start-2 xl:row-start-2 xl:h-full xl:flex-none ${mobileTab === "form" ? "hidden xl:flex" : ""}`
          : inChat
            ? "flex-1"
            : "min-h-full"
          } ${fullChat ? "px-0" : "px-4"
          } ${inChat
            ? "relative"
            : stepper
              ? "items-stretch justify-center py-4"
              : "items-center justify-center py-1 text-center sm:justify-start"
          }`}
      >
        {landingPage && (
          <div className="contents">
            <div
              aria-hidden
              className="mb-4 grid h-20 w-20 shrink-0 place-items-center rounded-[1.6rem] border border-white/35 bg-gradient-to-br from-[#32796d] via-[#15554f] to-[#102623] shadow-[0_12px_30px_rgba(21,85,79,0.25)] ring-4 ring-[#15554f]/[0.08]"
            >
              <Sparkles
                className="h-9 w-9 text-white drop-shadow-sm"
                strokeWidth={1.6}
              />
            </div>
            <h1 className="mt-0.5 mx-auto w-full min-w-0 max-w-[18rem] break-words text-center text-[1.35rem] font-black leading-[1.4] [overflow-wrap:anywhere]">
              سلام، امروز چطوری می‌تونم کمکتون کنم؟
            </h1>
            <p className={`mt-2 max-w-[16rem] text-xs leading-5 ${t.sub}`}>
              من اینجام تا کارهای اداری‌ات رو سریع‌تر و ساده‌تر انجام بدم.
            </p>
            {user && (
              <button
                type="button"
                onClick={handleLogout}
                className={`mt-2 text-[0.65rem] underline opacity-70 ${t.sub}`}
              >
                خروج از حساب ({user.mobile})
              </button>
            )}
          </div>
        )}

        {inChat && (
          <div
            ref={messagesScrollRef}
            dir="rtl"
            className={`mb-0 min-h-0 min-w-0 flex-1 overflow-x-hidden overflow-y-auto px-1 [scrollbar-gutter:stable] ${formPanelOpen ? "pb-3" : "pb-64"
              }`}
          >
            <div
              dir="rtl"
              className="mx-auto flex min-h-full min-w-0 w-full max-w-[52rem] flex-col justify-end gap-2.5"
            >
              {messages.length === 0 && (
                <div className={`flex justify-end`}>
                  <div className={`min-w-0 max-w-[90%] rounded-2xl border px-3 py-2 text-right text-sm leading-6 [overflow-wrap:anywhere] ${t.bubbleBot}`}>
                    <p className="whitespace-pre-wrap">
                      سلام! آیا می‌خواهید وارد حساب کاربری خود شوید یا ثبت‌نام کنید؟
                    </p>
                    <div className="mt-2 flex min-w-0 flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() => void sendToAgent("ورود", "login")}
                        className="max-w-full rounded-lg border px-3 py-1 text-xs"
                      >
                        ورود به حساب
                      </button>
                      <button
                        type="button"
                        onClick={() => void sendToAgent("ثبت‌نام", "register")}
                        className="max-w-full rounded-lg border px-3 py-1 text-xs"
                      >
                        ثبت نام
                      </button>
                    </div>
                  </div>
                </div>
              )}
              {messages.map((m) => (
                <div
                  key={m.id}
                  className={`flex min-w-0 max-w-full ${m.role === "user" ? "justify-start" : "justify-end"}`}
                >
                  <div
                    className={`min-w-0 max-w-[90%] break-words rounded-2xl border px-3 py-2 text-right text-sm leading-6 [overflow-wrap:anywhere] ${m.role === "user" ? t.bubbleUser : t.bubbleBot
                      }`}
                  >
                    {m.attachments?.length ? (
                      <div className="mb-1.5 flex flex-wrap gap-1.5">
                        {m.attachments.map((file) => (
                          <span
                            key={file.id}
                            className={`inline-flex max-w-full items-center gap-1 rounded-lg border px-2 py-1 text-[0.65rem] ${t.attachment}`}
                          >
                            <FileText className="h-3 w-3 shrink-0" />
                            <span className="truncate">{file.name}</span>
                          </span>
                        ))}
                      </div>
                    ) : null}
                    {m.text ? (
                      <>
                        <CopyMessageButton
                          text={m.text}
                          tone={m.role === "user" ? "user" : "assistant"}
                        />
                        {m.role === "assistant" ? (
                          <AssistantText text={m.text} />
                        ) : (
                          <p className="whitespace-pre-wrap">{m.text}</p>
                        )}

                      </>
                    ) : null}
                    {m.activity?.length ? (
                      <div className="mt-1.5 flex min-w-0 max-w-full flex-wrap gap-1">
                        {m.activity.map((step, stepIndex) => (
                          <span
                            key={`${step.key}-${stepIndex}`}
                            className={`inline-flex min-w-0 max-w-full items-start gap-1 whitespace-normal break-words rounded-md border px-1.5 py-0.5 text-[0.6rem] [overflow-wrap:anywhere] ${isDarkMode
                              ? "border-white/10 bg-white/[0.03] text-white/50"
                              : "border-[#e6eae3] bg-[#f6f8f3] text-[#68766c]"
                              }`}
                          >
                            <Sparkles className="mt-0.5 h-2.5 w-2.5 shrink-0 opacity-70" />
                            <span className="min-w-0">{step.label}</span>
                          </span>
                        ))}
                      </div>
                    ) : null}
                    {m.citations?.length ? (
                      <div
                        className={`mt-2 border-t pt-1.5 text-[0.65rem] ${isDarkMode
                          ? "border-white/10 text-white/60"
                          : "border-[#e6eae3] text-[#68766c]"
                          }`}
                        aria-label="منابع پاسخ"
                      >
                        <p className="mb-1 font-semibold">منابع</p>
                        <ul className="flex flex-col gap-1">
                          {m.citations.map((citation, index) => {
                            const reference = citation.reference ?? index + 1;
                            const label = `${citationSourceLabel(citation)}: ${citation.title || citation.source
                              }`;
                            const href = safeCitationHref(citation);
                            return (
                              <li key={`${reference}-${citation.source}-${citation.title}`}>
                                <span>[{reference}] </span>
                                {href ? (
                                  <a
                                    href={href}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="break-all underline underline-offset-2"
                                  >
                                    {label}
                                  </a>
                                ) : (
                                  <span>{label}</span>
                                )}
                              </li>
                            );
                          })}
                        </ul>
                      </div>
                    ) : null}
                  </div>
                </div>
              ))}
              {busy && (
                <div className={`flex flex-col gap-1 text-[0.7rem] ${t.sub}`}>
                  <div className="flex items-center gap-1.5">
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    {liveActivities.at(-1)?.label ?? BUSY_STAGES[busyStage] ?? BUSY_STAGES[0]}
                  </div>
                  {liveActivities.slice(0, -1).map((activity) => (
                    <span key={activity.key} className="opacity-70">• {activity.label}</span>
                  ))}
                </div>
              )}
              <div ref={bottomRef} />
            </div>
          </div>
        )}

        <div
          className={
            formPanelOpen
              ? "relative mt-3 mb-4 w-full max-w-[52rem] shrink-0 self-center"
              : inChat
                ? "absolute inset-x-4 bottom-5 z-20 mx-auto w-auto max-w-[52rem]"
                : "mt-5 w-full shrink-0"
          }
        >
          <div
            className={
              inChat
                ? `rounded-3xl border p-1 shadow-[0_8px_24px_rgba(40,68,61,0.14)] ${t.boxOuter}`
                : `rounded-2xl border p-1 shadow-[0_12px_30px_rgba(40,68,61,0.12)] ${t.boxOuter}`
            }
            style={{ background: t.boxOuterBg }}
          >
            {landingPage && (
              <div
                className={`flex items-center gap-1.5 px-2.5 py-1.5 text-[0.7rem] ${t.banner}`}
              >
                <Sparkles className="h-3.5 w-3.5 text-[#4f7aab]" />
                <span>با هوش مصنوعی کارهای اداری را سریع‌تر انجام دهید</span>
              </div>
            )}

            <div
              className={`px-2 pb-2 pt-1 ${inChat ? "min-h-[5.25rem] rounded-[1.35rem]" : "min-h-[6.5rem] rounded-xl"
                }`}
              style={{ background: t.boxInnerBg }}
            >
              {attachments.length > 0 || uploading ? (
                <div className="flex flex-wrap items-center gap-1.5 px-1 pt-1">
                  {attachments.map((file) => (
                    <span
                      key={file.id}
                      className={`inline-flex max-w-full items-center gap-1 rounded-lg border px-2 py-1 text-[0.65rem] ${t.chip}`}
                    >
                      <FileText className="h-3 w-3 shrink-0" />
                      <span className="max-w-[9rem] truncate">{file.name}</span>
                      <button
                        type="button"
                        onClick={() =>
                          setAttachments((prev) =>
                            prev.filter((item) => item.id !== file.id),
                          )
                        }
                        aria-label={`حذف پیوست ${file.name}`}
                        title="حذف پیوست"
                        className="rounded p-0.5 transition-opacity hover:opacity-70"
                      >
                        <X className="h-3 w-3" />
                      </button>
                    </span>
                  ))}
                  {uploading && (
                    <span
                      className={`inline-flex items-center gap-1 text-[0.65rem] ${t.sub}`}
                    >
                      <Loader2 className="h-3 w-3 animate-spin" />
                      در حال بارگذاری...
                    </span>
                  )}
                </div>
              ) : null}
              {fileError && (
                <p className="px-1 pt-1 text-[0.65rem] font-medium text-rose-500">
                  {fileError}
                </p>
              )}
              <textarea
                ref={composerRef}
                value={text}
                dir="rtl"
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    void handleSend();
                  }
                }}
                aria-label="درخواست جدید"
                placeholder="درخواستت را بنویس... (مثلاً: فرم مرخصی می‌خوام)"
                className="min-h-12 max-h-44 w-full resize-none overflow-hidden bg-transparent p-2 text-right text-sm leading-6 outline-none transition-[height] duration-150 ease-out placeholder:text-current placeholder:opacity-35"
                disabled={busy}
              />

              <div className="mt-2 flex items-center justify-between gap-2 border-t border-current/10 pt-2">
                <div className="flex items-center gap-1.5">
                  <input
                    ref={fileInputRef}
                    type="file"
                    multiple
                    accept={ATTACHMENT_ACCEPT}
                    className="hidden"
                    onChange={(e) => void handleFiles(e.target.files)}
                  />
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    disabled={
                      busy || uploading || attachments.length >= MAX_ATTACHMENTS
                    }
                    title="پیوست فایل"
                    className={`flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[0.7rem] transition-colors disabled:opacity-50 ${t.chip}`}
                  >
                    {uploading ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Paperclip className="h-3.5 w-3.5" />
                    )}
                    پیوست فایل
                  </button>
                </div>

                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    aria-label="ارسال درخواست"
                    disabled={(!text.trim() && attachments.length === 0) || busy || uploading}
                    onClick={() => void handleSend()}
                    className="rounded-full bg-[#15554f] p-1.5 text-white transition-colors hover:bg-[#246b61] disabled:bg-[#7fa6a1] disabled:opacity-100"
                  >
                    {busy ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <ArrowUp className="h-4 w-4" />
                    )}
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>

        {landingPage && (
          <div className="mt-3 grid w-full grid-cols-1 gap-2 sm:grid-cols-3">
            {suggestions.map(({ icon: Icon, title, desc }) => (
              <button
                key={title}
                type="button"
                onClick={() => setText(title)}
                className={`rounded-xl border p-2.5 text-right transition-colors hover:brightness-125 ${t.card}`}
                style={{ background: t.cardBg }}
              >
                <div className="mb-1 flex items-center gap-1.5 text-xs font-bold">
                  <Icon className={`h-3.5 w-3.5 ${t.iconColor}`} />
                  {title}
                </div>
                <p className={`text-[0.65rem] leading-4 ${t.cardDesc}`}>{desc}</p>
              </button>
            ))}
          </div>
        )}
      </div>
      {(stepper || sideForm) && (
        <aside
          id="mobile-form-panel"
          role="tabpanel"
          aria-labelledby="mobile-form-tab"
          className={`order-1 flex min-h-0 min-w-0 w-full flex-1 items-stretch overflow-hidden xl:col-start-1 xl:row-start-1 xl:row-span-2 xl:my-2 xl:flex-none ${mobileTab === "chat" ? "hidden xl:flex" : ""
            }`}
          aria-label="پنل فرم و فرآیند"
        >
          {stepper ? (
            <ProcessStepper
              payload={stepper}
              sessionId={sessionId}
              onClose={closeStepper}
              onSubmitted={(result) => {
                setFormError("");
                append({
                  role: "assistant",
                  text: result.trackingCode
                    ? `${result.message}\nکد پیگیری: ${result.trackingCode}`
                    : result.message,
                });
              }}
            />
          ) : sideForm ? (
            <div className={`h-full w-full overflow-y-auto rounded-2xl border p-4 ${isDarkMode ? "border-white/10 bg-[#14302c]" : "border-[#dfe4dc] bg-[#fbfcf9]"}`}>
              <InlineAgentForm
                form={sideForm}
                isDarkMode={isDarkMode}
                busy={busy}
                error={formError}
                onClose={closeSideForm}
                onSubmit={(values) => handleFormSubmit(sideForm, values)}
                onLink={handleFormLink}
              />
            </div>
          ) : null}
        </aside>
      )}
    </div>
  );
}

export default function ChatPanel() {
  return (
    <Suspense fallback={null}>
      <ChatPanelInner />
    </Suspense>
  );
}
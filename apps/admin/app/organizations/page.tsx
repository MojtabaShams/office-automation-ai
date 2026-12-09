"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Building2,
  Check,
  Loader2,
  Pencil,
  Plus,
  RefreshCw,
  Trash2,
  Upload,
} from "lucide-react";
import { useTheme } from "../../theme-context";
import { useAuth } from "../auth-context";
import ConfirmModal from "../../components/ConfirmModal";
import Modal from "../../components/Modal";
import {
  createOrganization,
  deleteOrganization,
  listOrganizations,
  updateOrganization,
  type Organization,
} from "../lib/admin-api";
import { toOrganizationLogoDataUrl } from "../lib/organization-logo";

type OrganizationForm = {
  name: string;
  slug: string;
  logoUrl: string;
  address: string;
  phone: string;
  email: string;
  description: string;
  isActive: boolean;
};

const emptyForm: OrganizationForm = {
  name: "",
  slug: "",
  logoUrl: "",
  address: "",
  phone: "",
  email: "",
  description: "",
  isActive: true,
};

function organizationForm(organization: Organization): OrganizationForm {
  return {
    name: organization.name,
    slug: organization.slug,
    logoUrl: organization.logoUrl,
    address: organization.address,
    phone: organization.phone,
    email: organization.email,
    description: organization.description,
    isActive: organization.isActive,
  };
}

export default function OrganizationsPage() {
  const { isDarkMode } = useTheme();
  const { hasPermission } = useAuth();
  const canView = hasPermission("organizations", "view");
  const canCreate = hasPermission("organizations", "create");
  const canUpdate = hasPermission("organizations", "update");
  const canDelete = hasPermission("organizations", "delete");

  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Organization | null>(null);
  const [form, setForm] = useState<OrganizationForm>(emptyForm);
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);
  const [processingLogo, setProcessingLogo] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<Organization | null>(null);
  const [deleting, setDeleting] = useState(false);
  const logoInputRef = useRef<HTMLInputElement>(null);

  const t = isDarkMode
    ? {
        text: "text-white",
        sub: "text-white/55",
        card: "border-white/10 bg-[#193632]/80",
        input: "border-white/10 bg-white/[0.06] text-white placeholder:text-white/35",
        chip: "border-white/15 bg-white/[0.06] text-white/85 hover:bg-white/[0.12]",
      }
    : {
        text: "text-[#28443d]",
        sub: "text-[#68766c]",
        card: "border-[#d5dad4] bg-[#fafbf9]/90",
        input: "border-[#d5dad4] bg-white text-[#28443d] placeholder:text-[#8c9587]",
        chip: "border-[#d5dad4] bg-[#f6f7f4] text-[#40584e] hover:bg-[#edf0eb]",
      };

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const payload = await listOrganizations();
      setOrganizations(payload.organizations);
    } catch (err) {
      setError(err instanceof Error ? err.message : "بارگذاری سازمان‌ها ناموفق بود.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (canView) void load();
  }, [canView, load]);

  const openCreate = () => {
    setEditing(null);
    setForm(emptyForm);
    setFormError("");
    setProcessingLogo(false);
    setModalOpen(true);
  };

  const openEdit = (organization: Organization) => {
    setEditing(organization);
    setForm(organizationForm(organization));
    setFormError("");
    setProcessingLogo(false);
    setModalOpen(true);
  };

  const handleLogoPick = async (file: File | undefined) => {
    if (!file) return;
    setFormError("");
    setProcessingLogo(true);
    try {
      const logoUrl = await toOrganizationLogoDataUrl(file);
      setForm((current) => ({ ...current, logoUrl }));
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "آماده‌سازی تصویر ناموفق بود.");
    } finally {
      setProcessingLogo(false);
      if (logoInputRef.current) logoInputRef.current.value = "";
    }
  };

  const save = async () => {
    setFormError("");
    if (form.name.trim().length < 2) {
      setFormError("نام سازمان باید حداقل ۲ نویسه باشد.");
      return;
    }
    if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(form.slug.trim())) {
      setFormError("کد سازمان باید با حروف کوچک انگلیسی یا عدد شروع شود و فقط از حروف، عدد و خط تیره تشکیل شود.");
      return;
    }

    setSaving(true);
    try {
      const input = {
        name: form.name.trim(),
        slug: form.slug.trim().toLowerCase(),
        logoUrl: form.logoUrl.trim(),
        address: form.address.trim(),
        phone: form.phone.trim(),
        email: form.email.trim(),
        description: form.description.trim(),
        isActive: form.isActive,
      };
      if (editing) {
        const updated = await updateOrganization(editing.id, input);
        setNotice(`اطلاعات سازمان «${updated.name}» ذخیره شد.`);
      } else {
        const created = await createOrganization(input);
        setNotice(`سازمان «${created.name}» ایجاد شد.`);
      }
      setModalOpen(false);
      setEditing(null);
      await load();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "ذخیره اطلاعات سازمان ناموفق بود.");
    } finally {
      setSaving(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    setError("");
    try {
      await deleteOrganization(deleteTarget.id);
      setNotice(`سازمان «${deleteTarget.name}» حذف شد.`);
      setDeleteTarget(null);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "حذف سازمان ناموفق بود.");
      setDeleteTarget(null);
    } finally {
      setDeleting(false);
    }
  };

  const inputClass = `w-full rounded-xl border px-3 py-2.5 text-sm outline-none transition focus:border-[#15554f] focus:ring-2 focus:ring-[#15554f]/15 ${t.input}`;

  if (!canView) {
    return (
      <p role="alert" className={`rounded-2xl border p-5 text-sm ${t.card} ${t.text}`}>
        دسترسی مشاهده سازمان‌ها را ندارید.
      </p>
    );
  }

  return (
    <div className={`w-full ${t.text}`} dir="rtl">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2.5 text-xl font-black">
            <Building2 aria-hidden="true" className="h-7 w-7 text-[#15554f]" />
            سازمان‌ها و واحدهای سازمانی
          </h1>
          <p className={`mt-1 text-xs ${t.sub}`}>
            ابتدا سازمان‌ها را تعریف کنید؛ نقش‌ها و کاربران به سازمان مشخصی وابسته می‌شوند.
          </p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => void load()}
            disabled={loading}
            className={`inline-flex items-center gap-1.5 rounded-full border px-3.5 py-2 text-xs ${t.chip}`}
          >
            {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
            بازخوانی
          </button>
          {canCreate && (
            <button
              type="button"
              onClick={openCreate}
              className="inline-flex items-center gap-1.5 rounded-full bg-[#15554f] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#246b61]"
            >
              <Plus className="h-3.5 w-3.5" />
              سازمان جدید
            </button>
          )}
        </div>
      </div>

      {error && (
        <p role="alert" className="mb-3 rounded-xl border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-600">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="mb-3 rounded-xl border border-emerald-500/25 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-700">
          {notice}
        </p>
      )}

      {loading ? (
        <div className={`flex h-48 items-center justify-center gap-2 rounded-2xl border text-sm ${t.card} ${t.sub}`}>
          <Loader2 className="h-4 w-4 animate-spin" />
          در حال بارگذاری سازمان‌ها...
        </div>
      ) : organizations.length === 0 ? (
        <div className={`rounded-2xl border p-6 text-center text-sm ${t.card} ${t.sub}`}>
          هنوز سازمانی ثبت نشده است.
        </div>
      ) : (
        <div className="grid gap-3 lg:grid-cols-2">
          {organizations.map((organization) => (
            <article key={organization.id} className={`rounded-2xl border p-4 ${t.card}`}>
              <div className="flex items-start gap-3">
                {organization.logoUrl ? (
                  <img
                    src={organization.logoUrl}
                    alt={`لوگوی ${organization.name}`}
                    className="h-12 w-12 shrink-0 rounded-xl border border-current/10 object-contain p-1"
                  />
                ) : (
                  <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-[#15554f]/10 text-[#15554f]">
                    <Building2 className="h-6 w-6" />
                  </span>
                )}
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-sm font-bold">{organization.name}</h2>
                    <span className="rounded-full bg-[#15554f]/10 px-2 py-0.5 font-mono text-[0.62rem] text-[#15554f]" dir="ltr">
                      {organization.slug}
                    </span>
                    <span className={`rounded-full px-2 py-0.5 text-[0.62rem] ${organization.isActive ? "bg-emerald-500/10 text-emerald-700" : "bg-rose-500/10 text-rose-600"}`}>
                      {organization.isActive ? "فعال" : "غیرفعال"}
                    </span>
                  </div>
                  {organization.description && (
                    <p className={`mt-1.5 text-xs leading-5 ${t.sub}`}>{organization.description}</p>
                  )}
                  <div className={`mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[0.68rem] ${t.sub}`}>
                    <span>{organization.roleCount} نقش</span>
                    <span>{organization.userCount} کاربر</span>
                    {organization.phone && <span dir="ltr">{organization.phone}</span>}
                    {organization.email && <span dir="ltr">{organization.email}</span>}
                    {organization.address && <span>{organization.address}</span>}
                  </div>
                </div>
                <div className="flex shrink-0 gap-1">
                  {canUpdate && (
                    <button
                      type="button"
                      onClick={() => openEdit(organization)}
                      aria-label={`ویرایش ${organization.name}`}
                      className={`rounded-lg border p-2 ${t.chip}`}
                    >
                      <Pencil className="h-3.5 w-3.5" />
                    </button>
                  )}
                  {canDelete && (
                    <button
                      type="button"
                      onClick={() => setDeleteTarget(organization)}
                      aria-label={`حذف ${organization.name}`}
                      className="rounded-lg border border-rose-500/20 p-2 text-rose-600 hover:bg-rose-500/10"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              </div>
            </article>
          ))}
        </div>
      )}

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editing ? `ویرایش سازمان «${editing.name}»` : "ثبت سازمان جدید"}
        maxWidthClass="max-w-2xl"
        footer={
          <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <button
              type="button"
              onClick={() => setModalOpen(false)}
              className={`rounded-xl border px-4 py-2.5 text-xs font-medium ${t.chip}`}
            >
              انصراف
            </button>
            <button
              type="button"
              onClick={() => void save()}
              disabled={saving || processingLogo}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-[#15554f] px-5 py-2.5 text-xs font-semibold text-white hover:bg-[#246b61] disabled:opacity-60"
            >
              {saving || processingLogo ? <Loader2 className="h-4 w-4 animate-spin" /> : <Check className="h-4 w-4" />}
              {processingLogo ? "در حال آماده‌سازی تصویر..." : editing ? "ذخیره تغییرات" : "ایجاد سازمان"}
            </button>
          </div>
        }
      >
        <div className="space-y-4" dir="rtl">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className={`text-xs font-medium ${t.sub}`}>
              نام سازمان
              <input
                value={form.name}
                onChange={(event) => setForm((current) => ({ ...current, name: event.target.value }))}
                className={`${inputClass} mt-1.5`}
                maxLength={120}
              />
            </label>
            <label className={`text-xs font-medium ${t.sub}`}>
              کد سازمان / Slug
              <input
                value={form.slug}
                onChange={(event) => setForm((current) => ({ ...current, slug: event.target.value.toLowerCase() }))}
                className={`${inputClass} mt-1.5`}
                dir="ltr"
                maxLength={80}
                placeholder="organization-code"
              />
            </label>
            <section
              className={`sm:col-span-2 rounded-2xl border p-3 ${
                isDarkMode ? "border-[#397c72]/35 bg-white/[0.03]" : "border-[#c9ddcf] bg-[#f3f8f3]"
              }`}
            >
              <div className="flex flex-wrap items-center gap-3">
                {form.logoUrl ? (
                  <img
                    src={form.logoUrl}
                    alt="پیش‌نمایش لوگوی سازمان"
                    className="h-16 w-16 shrink-0 rounded-xl border border-current/10 bg-white p-1 object-contain"
                  />
                ) : (
                  <span className="flex h-16 w-16 shrink-0 items-center justify-center rounded-xl bg-[#15554f]/10 text-[#15554f]">
                    <Building2 className="h-7 w-7" />
                  </span>
                )}
                <div className="min-w-0 flex-1">
                  <p className="text-xs font-semibold">لوگو یا تصویر سازمان</p>
                  <p className={`mt-1 text-[0.68rem] ${t.sub}`}>
                    تصویر PNG، JPG یا WebP تا ۸ مگابایت؛ برای ذخیره‌سازی بهینه می‌شود.
                  </p>
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <input
                      ref={logoInputRef}
                      id="organization-page-logo-upload"
                      type="file"
                      accept="image/png,image/jpeg,image/webp"
                      disabled={processingLogo}
                      onChange={(event) => void handleLogoPick(event.target.files?.[0])}
                      className="sr-only"
                    />
                    <label
                      htmlFor="organization-page-logo-upload"
                      className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-[#15554f] px-3 py-2 text-[0.7rem] font-medium text-white transition hover:bg-[#246b61]"
                    >
                      {processingLogo ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Upload className="h-3.5 w-3.5" />
                      )}
                      انتخاب تصویر از دستگاه
                    </label>
                    {form.logoUrl && (
                      <button
                        type="button"
                        onClick={() => setForm((current) => ({ ...current, logoUrl: "" }))}
                        className={`rounded-lg border px-3 py-2 text-[0.7rem] ${t.chip}`}
                      >
                        حذف تصویر
                      </button>
                    )}
                  </div>
                </div>
              </div>
            </section>
            <label className={`text-xs font-medium ${t.sub}`}>
              شماره تماس
              <input
                value={form.phone}
                onChange={(event) => setForm((current) => ({ ...current, phone: event.target.value }))}
                className={`${inputClass} mt-1.5`}
                dir="ltr"
                maxLength={32}
              />
            </label>
            <label className={`text-xs font-medium ${t.sub}`}>
              ایمیل
              <input
                value={form.email}
                onChange={(event) => setForm((current) => ({ ...current, email: event.target.value }))}
                className={`${inputClass} mt-1.5`}
                dir="ltr"
                type="email"
                maxLength={200}
              />
            </label>
            <label className={`text-xs font-medium ${t.sub} sm:col-span-2`}>
              آدرس
              <input
                value={form.address}
                onChange={(event) => setForm((current) => ({ ...current, address: event.target.value }))}
                className={`${inputClass} mt-1.5`}
                maxLength={1000}
              />
            </label>
            <label className={`text-xs font-medium ${t.sub} sm:col-span-2`}>
              توضیحات
              <textarea
                value={form.description}
                onChange={(event) => setForm((current) => ({ ...current, description: event.target.value }))}
                className={`${inputClass} mt-1.5 resize-y`}
                rows={3}
                maxLength={2000}
              />
            </label>
          </div>
          <label className={`flex items-center gap-2 text-xs ${t.text}`}>
            <input
              type="checkbox"
              checked={form.isActive}
              onChange={(event) => setForm((current) => ({ ...current, isActive: event.target.checked }))}
              className="h-4 w-4 accent-[#15554f]"
            />
            سازمان فعال است
          </label>
          {formError && (
            <p role="alert" className="rounded-lg border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-600">
              {formError}
            </p>
          )}
        </div>
      </Modal>

      <ConfirmModal
        open={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        onConfirm={() => void confirmDelete()}
        title="حذف سازمان"
        message={
          deleteTarget
            ? `سازمان «${deleteTarget.name}» فقط در صورتی حذف می‌شود که هیچ کاربر یا نقشی به آن وابسته نباشد. ادامه می‌دهید؟`
            : ""
        }
        confirmLabel={deleting ? "در حال حذف..." : "حذف سازمان"}
        danger
      />
    </div>
  );
}

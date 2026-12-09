"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Building2,
  ChevronDown,
  ChevronUp,
  Check,
  Loader2,
  Lock,
  Pencil,
  Search,
  ShieldCheck,
  Trash2,
  Upload,
  UserPlus,
  Users,
  X,
} from "lucide-react";
import { useTheme } from "../../theme-context";
import { useAuth } from "../auth-context";
import ConfirmModal from "../../components/ConfirmModal";
import Modal from "../../components/Modal";
import SearchMatchText, { countSearchMatches } from "../../components/SearchMatchText";
import ThemedSelect from "../../components/ThemedSelect";
import {
  createOrganization,
  createRole,
  deleteOrganization,
  deleteRole,
  getRoleCatalog,
  listOrganizations,
  listRoles,
  setRolePermissions,
  updateOrganization,
  updateRole,
  type Organization,
  type PermissionCatalog,
  type PermissionMatrix,
  type Role,
} from "../lib/admin-api";
import { toOrganizationLogoDataUrl } from "../lib/organization-logo";

type FormState = {
  name: string;
  code: string;
  description: string;
  organizationId: string;
  permissions: PermissionMatrix;
};

type OrganizationFormState = {
  name: string;
  slug: string;
  logoUrl: string;
  address: string;
  phone: string;
  email: string;
  description: string;
  isActive: boolean;
};

const emptyOrganizationForm: OrganizationFormState = {
  name: "",
  slug: "",
  logoUrl: "",
  address: "",
  phone: "",
  email: "",
  description: "",
  isActive: true,
};

function buildEmptyMatrix(catalog: PermissionCatalog | null): PermissionMatrix {
  const matrix: PermissionMatrix = {};
  catalog?.resources.forEach((resource) => {
    matrix[resource.resource] = Object.fromEntries(
      resource.actions.map((action) => [action.action, false]),
    );
  });
  return matrix;
}

function mergeMatrix(catalog: PermissionCatalog | null, source: PermissionMatrix): PermissionMatrix {
  const matrix = buildEmptyMatrix(catalog);
  Object.entries(source ?? {}).forEach(([resource, actions]) => {
    const target = matrix[resource];
    if (!target) return;
    Object.entries(actions ?? {}).forEach(([action, enabled]) => {
      if (action in target) target[action] = enabled === true;
    });
  });
  return matrix;
}

function countPermissions(matrix: PermissionMatrix): number {
  return Object.values(matrix).reduce(
    (total, actions) => total + Object.values(actions).filter(Boolean).length,
    0,
  );
}

function getOrganizationSearchFields(organization: Organization): string[] {
  return [
    organization.name,
    organization.slug,
    organization.isActive ? "فعال" : "غیرفعال",
    organization.description || organization.address || "توضیحی ثبت نشده است.",
    String(organization.roleCount),
    String(organization.userCount),
    organization.phone,
    organization.email,
  ];
}

function getRoleSearchFields(role: Role): string[] {
  return [
    role.name,
    role.code,
    role.isSystem ? "سیستمی" : "",
    role.description || "توضیحی ثبت نشده است.",
    String(countPermissions(role.permissions)),
    String(role.userCount),
  ];
}

export default function RolesPage() {
  const { isDarkMode } = useTheme();
  const { hasPermission } = useAuth();

  const [roles, setRoles] = useState<Role[]>([]);
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [activeMatch, setActiveMatch] = useState(0);
  const matchRefs = useRef<Array<HTMLElement | null>>([]);
  const [catalog, setCatalog] = useState<PermissionCatalog | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Role | null>(null);
  const [organizationSelectionLocked, setOrganizationSelectionLocked] = useState(false);
  const [form, setForm] = useState<FormState>({
    name: "",
    code: "",
    description: "",
    organizationId: "",
    permissions: {},
  });
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<Role | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [organizationModalOpen, setOrganizationModalOpen] = useState(false);
  const [editingOrganization, setEditingOrganization] = useState<Organization | null>(null);
  const [organizationForm, setOrganizationForm] = useState<OrganizationFormState>(emptyOrganizationForm);
  const [organizationFormError, setOrganizationFormError] = useState("");
  const [savingOrganization, setSavingOrganization] = useState(false);
  const [processingOrganizationLogo, setProcessingOrganizationLogo] = useState(false);
  const [organizationDeleteTarget, setOrganizationDeleteTarget] = useState<Organization | null>(null);
  const [deletingOrganization, setDeletingOrganization] = useState(false);
  const organizationLogoInputRef = useRef<HTMLInputElement>(null);

  const t = isDarkMode
    ? {
        text: "text-white",
        sub: "text-white/55",
        card: "border-white/10 bg-[#193632]/80",
        input: "border-white/10 bg-white/[0.06] text-white placeholder:text-white/35",
        chip: "border-white/15 bg-white/[0.06] text-white/85 hover:bg-white/[0.12]",
        primary: "bg-[#15554f] text-white hover:bg-[#246b61]",
      }
    : {
        text: "text-[#28443d]",
        sub: "text-[#68766c]",
        card: "border-[#d5dad4] bg-[#fafbf9]/90",
        input: "border-[#d5dad4] bg-white text-[#28443d] placeholder:text-[#8c9587]",
        chip: "border-[#d5dad4] bg-[#f6f7f4] text-[#40584e] hover:bg-[#edf0eb]",
        primary: "bg-[#15554f] text-white hover:bg-[#246b61]",
      };

  const organizationCard = isDarkMode
    ? "border-[#3d8176]/35 bg-[#1d423d]/90"
    : "border-[#bfd8c7] bg-[#f1f8f2]";

  const load = async () => {
    setLoading(true);
    setError("");
    try {
      const [rolePayload, catalogPayload, organizationsPayload] = await Promise.all([
        listRoles(),
        getRoleCatalog(),
        listOrganizations(),
      ]);
      setRoles(rolePayload.roles);
      setCatalog(catalogPayload);
      setOrganizations(organizationsPayload.organizations);
    } catch (err) {
      setError(err instanceof Error ? err.message : "بارگذاری نقش‌ها ناموفق بود.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const normalizedQuery = searchQuery.trim().toLocaleLowerCase();
  const organizationGroups = useMemo(
    () =>
      organizations.flatMap((organization) => {
        const organizationRoles = roles.filter((role) => role.organizationId === organization.id);
        const organizationMatches =
          !normalizedQuery ||
          getOrganizationSearchFields(organization).some((value) =>
            value.toLocaleLowerCase().includes(normalizedQuery),
          );
        const matchingRoles = organizationRoles.filter((role) =>
          getRoleSearchFields(role).some((value) =>
            value.toLocaleLowerCase().includes(normalizedQuery),
          ),
        );

        if (normalizedQuery && !organizationMatches && matchingRoles.length === 0) return [];
        return [
          {
            organization,
            roles: normalizedQuery && !organizationMatches ? matchingRoles : organizationRoles,
          },
        ];
      }),
    [normalizedQuery, organizations, roles],
  );
  const visibleItemCount = organizationGroups.reduce(
    (total, group) => total + 1 + group.roles.length,
    0,
  );
  const matchLayout = useMemo(() => {
    const starts = new Map<string, number>();
    let total = 0;
    const add = (key: string, text: string) => {
      const count = countSearchMatches(text, normalizedQuery);
      if (count === 0) return;
      starts.set(key, total);
      total += count;
    };

    organizationGroups.forEach(({ organization, roles: organizationRoles }) => {
      const organizationDescription =
        organization.description || organization.address || "توضیحی ثبت نشده است.";
      add(`organization:${organization.id}:name`, organization.name);
      add(`organization:${organization.id}:slug`, organization.slug);
      add(
        `organization:${organization.id}:status`,
        organization.isActive ? "فعال" : "غیرفعال",
      );
      add(`organization:${organization.id}:description`, organizationDescription);
      add(`organization:${organization.id}:roleCount`, String(organization.roleCount));
      add(`organization:${organization.id}:userCount`, String(organization.userCount));
      add(`organization:${organization.id}:phone`, organization.phone);
      add(`organization:${organization.id}:email`, organization.email);

      organizationRoles.forEach((role) => {
        add(`role:${role.id}:name`, role.name);
        add(`role:${role.id}:code`, role.code);
        if (role.isSystem) add(`role:${role.id}:system`, "سیستمی");
        add(
          `role:${role.id}:description`,
          role.description || "توضیحی ثبت نشده است.",
        );
        add(`role:${role.id}:permissionCount`, String(countPermissions(role.permissions)));
        add(`role:${role.id}:userCount`, String(role.userCount));
      });
    });

    return { starts, total };
  }, [normalizedQuery, organizationGroups]);
  const totalMatches = matchLayout.total;

  useEffect(() => {
    setActiveMatch(0);
  }, [normalizedQuery]);

  useEffect(() => {
    if (activeMatch >= totalMatches && activeMatch !== 0) setActiveMatch(0);
  }, [activeMatch, totalMatches]);

  useEffect(() => {
    if (!normalizedQuery || totalMatches === 0) return;
    matchRefs.current[activeMatch]?.scrollIntoView({ behavior: "smooth", block: "center" });
  }, [activeMatch, normalizedQuery, totalMatches]);

  const renderMatch = (key: string, text: string) => (
    <SearchMatchText
      text={text}
      query={normalizedQuery}
      startIndex={matchLayout.starts.get(key) ?? 0}
      activeIndex={activeMatch}
      registerRef={(index, element) => {
        matchRefs.current[index] = element;
      }}
    />
  );

  const navigateMatches = (direction: 1 | -1) => {
    if (totalMatches === 0) return;
    setActiveMatch((current) => (current + direction + totalMatches) % totalMatches);
  };

  const canCreateRole = hasPermission("roles", "create");
  const canUpdateRole = hasPermission("roles", "update");
  const canDeleteRole = hasPermission("roles", "delete");
  const canCreateOrganization = hasPermission("organizations", "create");
  const canUpdateOrganization = hasPermission("organizations", "update");
  const canDeleteOrganization = hasPermission("organizations", "delete");

  const isSuperAdmin = editing?.code === "super_admin";
  const lockedMatrix = useMemo(() => isSuperAdmin, [isSuperAdmin]);

  const openCreate = () => {
    setEditing(null);
    setOrganizationSelectionLocked(false);
    setForm({
      name: "",
      code: "",
      description: "",
      organizationId: "",
      permissions: buildEmptyMatrix(catalog),
    });
    setFormError("");
    setModalOpen(true);
  };

  const openCreateForOrganization = (organization: Organization) => {
    setEditing(null);
    setOrganizationSelectionLocked(true);
    setForm({
      name: "",
      code: "",
      description: "",
      organizationId: organization.id,
      permissions: buildEmptyMatrix(catalog),
    });
    setFormError("");
    setModalOpen(true);
  };

  const openEdit = (role: Role) => {
    setEditing(role);
    setOrganizationSelectionLocked(false);
    setForm({
      name: role.name,
      code: role.code,
      description: role.description,
      organizationId: role.organizationId,
      permissions: mergeMatrix(catalog, role.permissions),
    });
    setFormError("");
    setModalOpen(true);
  };

  const togglePermission = (resource: string, action: string) => {
    if (lockedMatrix) return;
    setForm((current) => ({
      ...current,
      permissions: {
        ...current.permissions,
        [resource]: {
          ...(current.permissions[resource] ?? {}),
          [action]: !current.permissions[resource]?.[action],
        },
      },
    }));
  };

  const save = async () => {
    setFormError("");
    if (form.name.trim().length < 2) {
      setFormError("نام نقش باید حداقل ۲ نویسه باشد.");
      return;
    }
    if (!editing && !/^[a-z][a-z0-9_]{2,49}$/.test(form.code.trim())) {
      setFormError("کد نقش باید با حرف شروع شود و فقط شامل حروف کوچک، رقم و زیرخط باشد.");
      return;
    }
    if (
      !editing &&
      !organizations.some(
        (organization) => organization.id === form.organizationId && organization.isActive,
      )
    ) {
      setFormError("سازمان فعالی را برای این نقش انتخاب کنید.");
      return;
    }

    setSaving(true);
    try {
      if (editing) {
        await updateRole(editing.id, {
          name: form.name.trim(),
          description: form.description.trim(),
        });
        if (!lockedMatrix) {
          await setRolePermissions(editing.id, form.permissions);
        }
        setNotice(`نقش «${form.name.trim()}» به‌روزرسانی شد.`);
      } else {
        await createRole({
          name: form.name.trim(),
          code: form.code.trim().toLowerCase(),
          description: form.description.trim(),
          permissions: form.permissions,
          organizationId: form.organizationId,
        });
        setNotice(`نقش «${form.name.trim()}» ایجاد شد.`);
      }
      setModalOpen(false);
      setEditing(null);
      await load();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "ذخیره نقش ناموفق بود.");
    } finally {
      setSaving(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await deleteRole(deleteTarget.id);
      setNotice(`نقش «${deleteTarget.name}» حذف شد.`);
      setDeleteTarget(null);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "حذف نقش ناموفق بود.");
      setDeleteTarget(null);
    } finally {
      setDeleting(false);
    }
  };

  const openCreateOrganization = () => {
    setEditingOrganization(null);
    setOrganizationForm(emptyOrganizationForm);
    setOrganizationFormError("");
    setProcessingOrganizationLogo(false);
    setOrganizationModalOpen(true);
  };

  const openEditOrganization = (organization: Organization) => {
    setEditingOrganization(organization);
    setOrganizationForm({
      name: organization.name,
      slug: organization.slug,
      logoUrl: organization.logoUrl,
      address: organization.address,
      phone: organization.phone,
      email: organization.email,
      description: organization.description,
      isActive: organization.isActive,
    });
    setOrganizationFormError("");
    setProcessingOrganizationLogo(false);
    setOrganizationModalOpen(true);
  };

  const handleOrganizationLogoPick = async (file: File | undefined) => {
    if (!file) return;
    setOrganizationFormError("");
    setProcessingOrganizationLogo(true);
    try {
      const logoUrl = await toOrganizationLogoDataUrl(file);
      setOrganizationForm((current) => ({ ...current, logoUrl }));
    } catch (err) {
      setOrganizationFormError(err instanceof Error ? err.message : "آماده‌سازی تصویر ناموفق بود.");
    } finally {
      setProcessingOrganizationLogo(false);
      if (organizationLogoInputRef.current) organizationLogoInputRef.current.value = "";
    }
  };

  const saveOrganization = async () => {
    setOrganizationFormError("");
    if (organizationForm.name.trim().length < 2) {
      setOrganizationFormError("نام سازمان باید حداقل ۲ نویسه باشد.");
      return;
    }
    const slug = organizationForm.slug.trim().toLowerCase();
    if (slug.length < 3 || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug)) {
      setOrganizationFormError("کد سازمان باید حداقل ۳ نویسه و شامل حروف کوچک انگلیسی، عدد یا خط تیره باشد.");
      return;
    }

    setSavingOrganization(true);
    try {
      const input = {
        name: organizationForm.name.trim(),
        slug,
        logoUrl: organizationForm.logoUrl.trim(),
        address: organizationForm.address.trim(),
        phone: organizationForm.phone.trim(),
        email: organizationForm.email.trim(),
        description: organizationForm.description.trim(),
        isActive: organizationForm.isActive,
      };
      const saved = editingOrganization
        ? await updateOrganization(editingOrganization.id, input)
        : await createOrganization(input);
      setNotice(
        editingOrganization
          ? `اطلاعات سازمان «${saved.name}» ذخیره شد.`
          : `سازمان «${saved.name}» ایجاد شد.`,
      );
      setOrganizationModalOpen(false);
      setEditingOrganization(null);
      await load();
    } catch (err) {
      setOrganizationFormError(
        err instanceof Error ? err.message : "ذخیره اطلاعات سازمان ناموفق بود.",
      );
    } finally {
      setSavingOrganization(false);
    }
  };

  const confirmDeleteOrganization = async () => {
    if (!organizationDeleteTarget) return;
    setDeletingOrganization(true);
    setError("");
    try {
      await deleteOrganization(organizationDeleteTarget.id);
      setNotice(`سازمان «${organizationDeleteTarget.name}» حذف شد.`);
      setOrganizationDeleteTarget(null);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "حذف سازمان ناموفق بود.");
      setOrganizationDeleteTarget(null);
    } finally {
      setDeletingOrganization(false);
    }
  };

  return (
    <div className={`w-full ${t.text}`}>
      <h1 className="mb-1 flex items-center gap-2.5 text-xl font-black">
        <ShieldCheck aria-hidden="true" className="h-7 w-7 text-[#15554f]" />
        نقش‌ها و سازمان‌ها
      </h1>
      <p className={`mb-4 text-xs ${t.sub}`}>
        سازمان‌ها و نقش‌ها را مدیریت کنید؛ هنگام تعریف هر نقش، سازمان مربوط به آن را انتخاب نمایید.
      </p>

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

      <div className={`mb-3 flex flex-wrap items-center gap-2 rounded-2xl border p-3 ${t.card}`}>
        {canCreateOrganization && (
          <button
            type="button"
            onClick={openCreateOrganization}
            className={`flex items-center gap-1.5 rounded-full px-3.5 py-2 text-xs font-medium transition-colors ${t.primary}`}
          >
            <Building2 className="h-3.5 w-3.5" />
            ثبت سازمان جدید
          </button>
        )}
        <button
          type="button"
          onClick={openCreate}
          disabled={!canCreateRole || !catalog || !organizations.some((organization) => organization.isActive)}
          title={!canCreateRole ? "دسترسی ایجاد نقش را ندارید" : undefined}
          className={`flex items-center gap-1.5 rounded-full border px-3.5 py-2 text-xs font-medium transition-colors disabled:opacity-50 ${t.chip}`}
        >
          <UserPlus className="h-3.5 w-3.5" />
          نقش جدید
        </button>
        <div className={`flex min-w-0 flex-1 items-center gap-2 rounded-full border px-3 py-2 text-xs ${t.input}`}>
          <Search className="h-3.5 w-3.5 shrink-0 opacity-60" />
          <input
            value={searchQuery}
            onChange={(event) => setSearchQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                navigateMatches(event.shiftKey ? -1 : 1);
              } else if (event.key === "Escape") {
                setSearchQuery("");
                setActiveMatch(0);
              }
            }}
            placeholder="جستجو در سازمان‌ها و نقش‌ها..."
            aria-label="جستجو در سازمان‌ها و نقش‌ها"
            className="min-w-0 flex-1 bg-transparent text-xs outline-none placeholder:opacity-50"
          />
          {normalizedQuery && (
            <>
              <span className="shrink-0 text-[0.65rem] tabular-nums opacity-60" dir="ltr">
                {totalMatches > 0 ? `${activeMatch + 1}/${totalMatches}` : "0/0"}
              </span>
              <button
                type="button"
                onClick={() => navigateMatches(-1)}
                disabled={totalMatches === 0}
                aria-label="نتیجه قبلی"
                className="rounded-md p-1 transition-colors hover:bg-black/5 disabled:opacity-30"
              >
                <ChevronUp className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={() => navigateMatches(1)}
                disabled={totalMatches === 0}
                aria-label="نتیجه بعدی"
                className="rounded-md p-1 transition-colors hover:bg-black/5 disabled:opacity-30"
              >
                <ChevronDown className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={() => {
                  setSearchQuery("");
                  setActiveMatch(0);
                }}
                aria-label="پاک کردن جستجو"
                className="rounded-md p-1 transition-colors hover:bg-black/5"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </>
          )}
        </div>
        <span className={`mr-auto whitespace-nowrap px-2 text-[0.7rem] ${t.sub}`}>
          {visibleItemCount} مورد
        </span>
      </div>

      {loading ? (
        <div className={`flex h-48 items-center justify-center gap-2 rounded-2xl border text-sm ${t.card} ${t.sub}`}>
          <Loader2 className="h-4 w-4 animate-spin" />
          در حال بارگذاری نقش‌ها و سازمان‌ها...
        </div>
      ) : visibleItemCount === 0 ? (
        <div className={`rounded-2xl border p-6 text-center text-sm ${t.card} ${t.sub}`}>
          {normalizedQuery
            ? `جستجویی برای «${searchQuery.trim()}» پیدا نشد.`
            : "هنوز سازمان یا نقشی ثبت نشده است."}
        </div>
      ) : (
        <div className="grid gap-3 lg:grid-cols-2">
          {organizationGroups.map(({ organization, roles: organizationRoles }) => (
            <article
              key={`organization-${organization.id}`}
              className={`rounded-2xl border p-4 transition-colors ${organizationCard}`}
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="flex min-w-0 items-start gap-3">
                  {organization.logoUrl ? (
                    <img
                      src={organization.logoUrl}
                      alt={`لوگوی ${organization.name}`}
                      className="h-10 w-10 shrink-0 rounded-lg object-contain"
                    />
                  ) : (
                    <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-[#15554f]/10 text-[#15554f]">
                      <Building2 className="h-5 w-5" />
                    </span>
                  )}
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-sm font-bold">
                        {renderMatch(`organization:${organization.id}:name`, organization.name)}
                      </h2>
                      <span className="rounded-full bg-[#15554f]/10 px-2 py-0.5 font-mono text-[0.62rem] text-[#15554f]" dir="ltr">
                        {renderMatch(`organization:${organization.id}:slug`, organization.slug)}
                      </span>
                      <span className={`rounded-full px-2 py-0.5 text-[0.62rem] ${organization.isActive ? "bg-emerald-500/10 text-emerald-700" : "bg-rose-500/10 text-rose-600"}`}>
                        {renderMatch(
                          `organization:${organization.id}:status`,
                          organization.isActive ? "فعال" : "غیرفعال",
                        )}
                      </span>
                    </div>
                    <p className={`mt-1.5 text-[0.7rem] leading-5 ${t.sub}`}>
                      {renderMatch(
                        `organization:${organization.id}:description`,
                        organization.description || organization.address || "توضیحی ثبت نشده است.",
                      )}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => openEditOrganization(organization)}
                    disabled={!canUpdateOrganization}
                    className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-[0.68rem] transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${t.chip}`}
                  >
                    <Pencil className="h-3.5 w-3.5" />
                    ویرایش
                  </button>
                  <button
                    type="button"
                    onClick={() => openCreateForOrganization(organization)}
                    disabled={!canCreateRole || !catalog || !organization.isActive}
                    title={
                      !organization.isActive
                        ? "برای سازمان غیرفعال نمی‌توان نقش تعریف کرد"
                        : !canCreateRole
                          ? "دسترسی ایجاد نقش را ندارید"
                          : "ثبت نقش برای این سازمان"
                    }
                    className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-[0.68rem] transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${t.chip}`}
                  >
                    <UserPlus className="h-3.5 w-3.5" />
                    ثبت نقش
                  </button>
                  <button
                    type="button"
                    onClick={() => setOrganizationDeleteTarget(organization)}
                    disabled={!canDeleteOrganization || organization.userCount > 0 || organization.roleCount > 0}
                    title={
                      organization.userCount > 0 || organization.roleCount > 0
                        ? "ابتدا کاربران و نقش‌های وابسته را جابه‌جا کنید."
                        : !canDeleteOrganization
                          ? "دسترسی حذف سازمان را ندارید"
                          : "حذف سازمان"
                    }
                    className="inline-flex items-center gap-1 rounded-lg border border-rose-500/20 px-2.5 py-1.5 text-[0.68rem] text-rose-600 transition-colors hover:bg-rose-500/10 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    حذف
                  </button>
                </div>
              </div>
              <div className={`mt-3 flex flex-wrap items-center gap-3 border-t pt-3 text-[0.68rem] ${t.sub} ${isDarkMode ? "border-white/10" : "border-[#e6e9e3]"}`}>
                <span className="inline-flex items-center gap-1">
                  <ShieldCheck className="h-3.5 w-3.5" />
                  {renderMatch(
                    `organization:${organization.id}:roleCount`,
                    String(organization.roleCount),
                  )}{" "}
                  نقش
                </span>
                <span className="inline-flex items-center gap-1">
                  <Users className="h-3.5 w-3.5" />
                  {renderMatch(
                    `organization:${organization.id}:userCount`,
                    String(organization.userCount),
                  )}{" "}
                  کاربر
                </span>
                {organization.phone && (
                  <span dir="ltr">
                    {renderMatch(`organization:${organization.id}:phone`, organization.phone)}
                  </span>
                )}
                {organization.email && (
                  <span dir="ltr">
                    {renderMatch(`organization:${organization.id}:email`, organization.email)}
                  </span>
                )}
              </div>
              <div className={`mt-3 space-y-2 border-t pt-3 ${isDarkMode ? "border-white/10" : "border-[#e6e9e3]"}`}>
                {organizationRoles.length === 0 ? (
                  <p className={`px-1 py-1 text-[0.68rem] ${t.sub}`}>
                    {normalizedQuery
                      ? "نقشی مطابق جستجو در این سازمان پیدا نشد."
                      : "برای این سازمان هنوز نقشی ثبت نشده است."}
                  </p>
                ) : (
                  organizationRoles.map((role) => (
                    <div
                      key={role.id}
                      className={`rounded-xl border px-3 py-2.5 ${
                        isDarkMode
                          ? "border-white/10 bg-white/[0.035]"
                          : "border-[#dfe5df] bg-white/70"
                      }`}
                    >
                      <div className="flex min-w-0 items-start justify-between gap-2">
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <h3 className="text-xs font-semibold">
                              {renderMatch(`role:${role.id}:name`, role.name)}
                            </h3>
                            <span className="rounded-full bg-[#15554f]/10 px-2 py-0.5 font-mono text-[0.6rem] text-[#15554f]" dir="ltr">
                              {renderMatch(`role:${role.id}:code`, role.code)}
                            </span>
                            {role.isSystem && (
                              <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[0.6rem] ${t.chip}`}>
                                <Lock className="h-3 w-3" />
                                {renderMatch(`role:${role.id}:system`, "سیستمی")}
                              </span>
                            )}
                          </div>
                          <p className={`mt-1 text-[0.68rem] leading-5 ${t.sub}`}>
                            {renderMatch(
                              `role:${role.id}:description`,
                              role.description || "توضیحی ثبت نشده است.",
                            )}
                          </p>
                        </div>
                        <div className="flex shrink-0 items-center gap-1">
                          <button
                            type="button"
                            onClick={() => openEdit(role)}
                            disabled={!canUpdateRole}
                            aria-label={`ویرایش نقش ${role.name}`}
                            title="ویرایش نقش"
                            className={`rounded-lg border p-1.5 transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${t.chip}`}
                          >
                            <Pencil className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => setDeleteTarget(role)}
                            disabled={!canDeleteRole || role.isSystem}
                            aria-label={`حذف نقش ${role.name}`}
                            title={
                              role.isSystem
                                ? "نقش‌های سیستمی قابل حذف نیستند"
                                : !canDeleteRole
                                  ? "دسترسی حذف نقش را ندارید"
                                  : "حذف نقش"
                            }
                            className="rounded-lg border border-rose-500/20 p-1.5 text-rose-600 transition-colors hover:bg-rose-500/10 disabled:cursor-not-allowed disabled:opacity-40"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                      <div className={`mt-2 flex flex-wrap items-center gap-3 text-[0.64rem] ${t.sub}`}>
                        <span className="inline-flex items-center gap-1">
                          <ShieldCheck className="h-3.5 w-3.5" />
                          {renderMatch(
                            `role:${role.id}:permissionCount`,
                            String(countPermissions(role.permissions)),
                          )}{" "}
                          دسترسی
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <Users className="h-3.5 w-3.5" />
                          {renderMatch(`role:${role.id}:userCount`, String(role.userCount))} کاربر
                        </span>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </article>
          ))}
        </div>
      )}

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editing ? `ویرایش نقش «${editing.name}»` : "ایجاد نقش جدید"}
        maxWidthClass="max-w-3xl"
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
              onClick={save}
              disabled={saving}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-l from-[#15554f] to-[#246b61] px-5 py-2.5 text-xs font-semibold text-white shadow-sm shadow-[#15554f]/20 transition hover:brightness-110 disabled:opacity-60"
            >
              {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Check className="h-4 w-4" />}
              {editing ? "ذخیره تغییرات" : "ایجاد نقش"}
            </button>
          </div>
        }
      >
        <div className="space-y-4" dir="rtl">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="role-name" className={`mb-1.5 block text-xs font-medium ${t.sub}`}>
                نام نقش
              </label>
              <input
                id="role-name"
                value={form.name}
                onChange={(event) => setForm((current) => ({ ...current, name: event.target.value }))}
                placeholder="مثلاً کارشناس منابع انسانی"
                className={`w-full rounded-xl border px-3 py-2.5 text-sm outline-none transition focus:border-[#15554f] focus:ring-2 focus:ring-[#15554f]/15 ${t.input}`}
              />
            </div>
            <div>
              <label htmlFor="role-organization" className={`mb-1.5 block text-xs font-medium ${t.sub}`}>
                سازمان مربوطه
              </label>
              {editing || organizationSelectionLocked ? (
                <p className={`rounded-xl border px-3 py-2.5 text-sm ${t.input}`}>
                  {editing?.organizationName ??
                    organizations.find((organization) => organization.id === form.organizationId)?.name}
                </p>
              ) : (
                <ThemedSelect
                  id="role-organization"
                  value={form.organizationId}
                  onChange={(event) =>
                    setForm((current) => ({ ...current, organizationId: event.target.value }))
                  }
                  wrapperClassName="w-full"
                  className={`w-full rounded-xl border py-2.5 pl-9 pr-3 text-sm outline-none transition focus:border-[#15554f] focus:ring-2 focus:ring-[#15554f]/15 ${t.input}`}
                  arrowClassName={`left-3 ${t.sub}`}
                >
                  <option value="" style={{ backgroundColor: "#fff", color: "#111827" }}>
                    انتخاب سازمان
                  </option>
                  {organizations.filter((organization) => organization.isActive).map((organization) => (
                    <option key={organization.id} value={organization.id} style={{ backgroundColor: "#fff", color: "#111827" }}>
                      {organization.name}
                    </option>
                  ))}
                </ThemedSelect>
              )}
            </div>
            <div>
              <label htmlFor="role-code" className={`mb-1.5 block text-xs font-medium ${t.sub}`}>
                کد نقش {editing ? "(غیرقابل تغییر)" : ""}
              </label>
              <input
                id="role-code"
                value={form.code}
                onChange={(event) => setForm((current) => ({ ...current, code: event.target.value }))}
                disabled={Boolean(editing)}
                dir="ltr"
                placeholder="hr_expert"
                className={`w-full rounded-xl border px-3 py-2.5 text-sm outline-none transition focus:border-[#15554f] focus:ring-2 focus:ring-[#15554f]/15 disabled:opacity-60 ${t.input}`}
              />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="role-description" className={`mb-1.5 block text-xs font-medium ${t.sub}`}>
                توضیحات
              </label>
              <textarea
                id="role-description"
                value={form.description}
                onChange={(event) => setForm((current) => ({ ...current, description: event.target.value }))}
                rows={2}
                className={`w-full resize-y rounded-xl border px-3 py-2.5 text-sm outline-none transition focus:border-[#15554f] focus:ring-2 focus:ring-[#15554f]/15 ${t.input}`}
              />
            </div>
          </div>

          {lockedMatrix ? (
            <p className={`rounded-xl border px-3 py-2.5 text-xs leading-5 ${t.chip}`}>
              دسترسی‌های نقش «مدیر کل سامانه» قابل تغییر نیست تا هیچ‌گاه دسترسی کامل از دست نرود.
            </p>
          ) : (
            <section className={`overflow-hidden rounded-2xl border ${isDarkMode ? "border-white/10" : "border-[#e1e6df]"}`}>
              <div className={`border-b px-3 py-2 text-xs font-semibold ${t.sub} ${isDarkMode ? "border-white/10" : "border-[#e1e6df]"}`}>
                دسترسی‌ها {editing?.code === "employee" ? "(دسترسی «ورود به پنل مدیریت» باید فعال بماند)" : ""}
              </div>
              <div className="max-h-[46vh] overflow-y-auto">
                {catalog?.resources.map((resource) => (
                  <div
                    key={resource.resource}
                    className={`flex flex-wrap items-center justify-between gap-2 border-b px-3 py-2.5 last:border-b-0 ${
                      isDarkMode ? "border-white/[0.06]" : "border-[#eef0ec]"
                    }`}
                  >
                    <span className="text-xs font-medium">{resource.label}</span>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {resource.actions.map((action) => {
                        const enabled = form.permissions[resource.resource]?.[action.action] === true;
                        return (
                          <button
                            key={action.action}
                            type="button"
                            aria-pressed={enabled}
                            onClick={() => togglePermission(resource.resource, action.action)}
                            className={`rounded-full border px-2.5 py-1 text-[0.65rem] transition-colors ${
                              enabled
                                ? "border-[#15554f] bg-[#15554f] text-white"
                                : isDarkMode
                                  ? "border-white/15 bg-white/[0.04] text-white/60 hover:bg-white/[0.1]"
                                  : "border-[#d5dad4] bg-white text-[#68766c] hover:bg-[#edf0eb]"
                            }`}
                          >
                            {action.label}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          {formError && (
            <p role="alert" className="rounded-lg border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-600">
              {formError}
            </p>
          )}
        </div>
      </Modal>

      <Modal
        open={organizationModalOpen}
        onClose={() => setOrganizationModalOpen(false)}
        title={editingOrganization ? `ویرایش سازمان «${editingOrganization.name}»` : "ثبت سازمان جدید"}
        maxWidthClass="max-w-2xl"
        footer={
          <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <button
              type="button"
              onClick={() => setOrganizationModalOpen(false)}
              className={`rounded-xl border px-4 py-2.5 text-xs font-medium ${t.chip}`}
            >
              انصراف
            </button>
            <button
              type="button"
              onClick={() => void saveOrganization()}
              disabled={savingOrganization || processingOrganizationLogo}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-[#15554f] px-5 py-2.5 text-xs font-semibold text-white hover:bg-[#246b61] disabled:opacity-60"
            >
              {savingOrganization || processingOrganizationLogo ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Check className="h-4 w-4" />
              )}
              {processingOrganizationLogo
                ? "در حال آماده‌سازی تصویر..."
                : editingOrganization
                  ? "ذخیره تغییرات"
                  : "ایجاد سازمان"}
            </button>
          </div>
        }
      >
        <div className="space-y-4" dir="rtl">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className={`text-xs font-medium ${t.sub}`}>
              نام سازمان
              <input
                value={organizationForm.name}
                onChange={(event) =>
                  setOrganizationForm((current) => ({ ...current, name: event.target.value }))
                }
                maxLength={120}
                className={`mt-1.5 w-full rounded-xl border px-3 py-2.5 text-sm outline-none transition focus:border-[#15554f] focus:ring-2 focus:ring-[#15554f]/15 ${t.input}`}
              />
            </label>
            <label className={`text-xs font-medium ${t.sub}`}>
              کد سازمان
              <input
                value={organizationForm.slug}
                onChange={(event) =>
                  setOrganizationForm((current) => ({
                    ...current,
                    slug: event.target.value.toLowerCase(),
                  }))
                }
                maxLength={80}
                dir="ltr"
                placeholder="organization-code"
                className={`mt-1.5 w-full rounded-xl border px-3 py-2.5 text-sm outline-none transition focus:border-[#15554f] focus:ring-2 focus:ring-[#15554f]/15 ${t.input}`}
              />
            </label>
            <section
              className={`sm:col-span-2 rounded-2xl border p-3 ${
                isDarkMode ? "border-[#397c72]/35 bg-white/[0.03]" : "border-[#c9ddcf] bg-[#f3f8f3]"
              }`}
            >
              <div className="flex flex-wrap items-center gap-3">
                {organizationForm.logoUrl ? (
                  <img
                    src={organizationForm.logoUrl}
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
                      ref={organizationLogoInputRef}
                      id="organization-logo-upload"
                      type="file"
                      accept="image/png,image/jpeg,image/webp"
                      disabled={processingOrganizationLogo}
                      onChange={(event) => void handleOrganizationLogoPick(event.target.files?.[0])}
                      className="sr-only"
                    />
                    <label
                      htmlFor="organization-logo-upload"
                      className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-[#15554f] px-3 py-2 text-[0.7rem] font-medium text-white transition hover:bg-[#246b61]"
                    >
                      {processingOrganizationLogo ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Upload className="h-3.5 w-3.5" />
                      )}
                      انتخاب تصویر از دستگاه
                    </label>
                    {organizationForm.logoUrl && (
                      <button
                        type="button"
                        onClick={() =>
                          setOrganizationForm((current) => ({ ...current, logoUrl: "" }))
                        }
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
                value={organizationForm.phone}
                onChange={(event) =>
                  setOrganizationForm((current) => ({ ...current, phone: event.target.value }))
                }
                maxLength={32}
                dir="ltr"
                className={`mt-1.5 w-full rounded-xl border px-3 py-2.5 text-sm outline-none transition focus:border-[#15554f] focus:ring-2 focus:ring-[#15554f]/15 ${t.input}`}
              />
            </label>
            <label className={`text-xs font-medium ${t.sub}`}>
              ایمیل
              <input
                type="email"
                value={organizationForm.email}
                onChange={(event) =>
                  setOrganizationForm((current) => ({ ...current, email: event.target.value }))
                }
                maxLength={200}
                dir="ltr"
                className={`mt-1.5 w-full rounded-xl border px-3 py-2.5 text-sm outline-none transition focus:border-[#15554f] focus:ring-2 focus:ring-[#15554f]/15 ${t.input}`}
              />
            </label>
            <label className={`text-xs font-medium ${t.sub} sm:col-span-2`}>
              آدرس
              <input
                value={organizationForm.address}
                onChange={(event) =>
                  setOrganizationForm((current) => ({ ...current, address: event.target.value }))
                }
                maxLength={1000}
                className={`mt-1.5 w-full rounded-xl border px-3 py-2.5 text-sm outline-none transition focus:border-[#15554f] focus:ring-2 focus:ring-[#15554f]/15 ${t.input}`}
              />
            </label>
            <label className={`text-xs font-medium ${t.sub} sm:col-span-2`}>
              توضیحات
              <textarea
                value={organizationForm.description}
                onChange={(event) =>
                  setOrganizationForm((current) => ({
                    ...current,
                    description: event.target.value,
                  }))
                }
                rows={3}
                maxLength={2000}
                className={`mt-1.5 w-full resize-y rounded-xl border px-3 py-2.5 text-sm outline-none transition focus:border-[#15554f] focus:ring-2 focus:ring-[#15554f]/15 ${t.input}`}
              />
            </label>
          </div>
          <label className={`flex items-center gap-2 text-xs ${t.text}`}>
            <input
              type="checkbox"
              checked={organizationForm.isActive}
              onChange={(event) =>
                setOrganizationForm((current) => ({ ...current, isActive: event.target.checked }))
              }
              className="h-4 w-4 accent-[#15554f]"
            />
            سازمان فعال است
          </label>
          {organizationFormError && (
            <p role="alert" className="rounded-lg border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-600">
              {organizationFormError}
            </p>
          )}
        </div>
      </Modal>

      <ConfirmModal
        open={Boolean(organizationDeleteTarget)}
        onClose={() => setOrganizationDeleteTarget(null)}
        onConfirm={confirmDeleteOrganization}
        title="حذف سازمان"
        message={
          organizationDeleteTarget
            ? `سازمان «${organizationDeleteTarget.name}» فقط در صورتی حذف می‌شود که هیچ کاربر یا نقشی به آن وابسته نباشد. ادامه می‌دهید؟`
            : ""
        }
        confirmLabel={deletingOrganization ? "در حال حذف..." : "حذف سازمان"}
        danger
      />

      <ConfirmModal
        open={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        onConfirm={confirmDelete}
        title="حذف نقش"
        message={
          deleteTarget
            ? `نقش «${deleteTarget.name}» حذف می‌شود. این عمل فقط برای نقش‌های بدون کاربر امکان‌پذیر است. ادامه می‌دهید؟`
            : ""
        }
        confirmLabel={deleting ? "در حال حذف..." : "حذف نقش"}
        danger
      />
    </div>
  );
}

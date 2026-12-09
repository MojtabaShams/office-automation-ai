/**
 * View model for the API-backed users table.
 *
 * The backend returns camelCase payloads (``AdminUser``); the table and the
 * form work with real ``Date`` objects so sorting/filtering keep working.
 */

import type { AdminUser } from "./admin-api";

export type AdminUserRow = {
  id: string;
  fullName: string;
  username: string;
  avatar: string;
  email: string;
  phone: string;
  nationalId: string;
  unit: string;
  organizationId: string;
  organizationName: string;
  role: string;
  roleCode: string;
  roleId: string;
  status: "active" | "inactive";
  /** Registration date on the server (``created_at``). */
  hireDate: Date;
  createdAt: Date;
  lastLoginAt: Date | null;
};

function toDate(value: string | null): Date | null {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function toAdminUserRow(user: AdminUser): AdminUserRow {
  return {
    id: user.id,
    fullName: user.fullName,
    username: user.username,
    avatar: user.avatar,
    email: user.email,
    phone: user.phone,
    nationalId: user.nationalId,
    unit: user.unit,
    organizationId: user.organizationId,
    organizationName: user.organizationName || user.unit,
    role: user.role,
    roleCode: user.roleCode,
    roleId: user.accessLevelId,
    status: user.status,
    hireDate: toDate(user.hireDate) ?? new Date(0),
    createdAt: toDate(user.createdAt) ?? new Date(0),
    lastLoginAt: toDate(user.lastLoginAt),
  };
}

export type UserFormValues = {
  fullName: string;
  email: string;
  phone: string;
  nationalId: string;
  avatar: string;
  unit: string;
  organizationId: string;
  roleId: string;
  password: string;
  passwordConfirm: string;
  isActive: boolean;
};

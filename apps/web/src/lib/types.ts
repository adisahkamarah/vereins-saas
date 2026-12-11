export type User = {
  id: string;
  email: string;
  name: string;
  mfa_enabled: boolean;
  /** Unused 2FA backup codes (only from /auth/me, when 2FA is on). */
  backup_codes_remaining?: number | null;
};

export type Org = {
  id: string;
  name: string;
  legal_form: string;
  is_nonprofit: boolean;
  creditor_id: string | null;
  fiscal_year_start_month: number;
  enabled_modules: string[];
};

export type MyOrg = { org: Org; role_key: string; role_name: string };

export type OrgSession = MyOrg & {
  permissions: string[];
  /** Held through the role but inactive until 2FA is switched on. */
  mfa_pending_permissions?: string[];
  member_scope: MemberScope;
  /** Department scope for HR data, set separately from the member scope. */
  hr_scope: MemberScope;
  /** Departments whose members the user may access; null = all members. */
  scope_department_ids: string[] | null;
};

export type Role = {
  id: string;
  key: string;
  name: string;
  is_system: boolean;
  permissions: string[];
  member_scope: MemberScope;
  hr_scope: MemberScope;
};

export type MemberScope = "all" | "own_departments";

export type Department = {
  id: string;
  name: string;
  parent_id: string | null;
  archived_at: string | null;
};

export type OrgUser = {
  membership_id: string;
  user_id: string;
  email: string;
  name: string;
  role_key: string;
  status: "active" | "suspended";
  department_ids: string[];
};

export type AuditEvent = {
  id: number;
  actor_user_id: string | null;
  entity: string;
  entity_id: string | null;
  action: string;
  diff: Record<string, unknown>;
  at: string;
};

export type Dashboard = {
  active_users: number;
  departments: number;
  roles: number;
  recent_activity: AuditEvent[] | null;
};

export type Invitation = {
  id: string;
  email: string;
  role_key: string;
  expires_at: string;
  created_at: string;
};

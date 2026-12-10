export type User = { id: string; email: string; name: string; mfa_enabled: boolean };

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

export type OrgSession = MyOrg & { permissions: string[] };

export type Role = {
  id: string;
  key: string;
  name: string;
  is_system: boolean;
  permissions: string[];
};

export type OrgUser = {
  membership_id: string;
  user_id: string;
  email: string;
  name: string;
  role_key: string;
  status: "active" | "suspended";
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

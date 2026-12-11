"use client";

import { useCallback, useEffect, useState } from "react";
import { Mail, X } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { errorMessage } from "@/lib/messages";
import { formatDateTime } from "@/lib/format";
import { useOrg } from "@/lib/org";
import { useSession } from "@/lib/session";
import type { Department, Invitation, OrgUser, Role } from "@/lib/types";
import { useDepartments } from "@/lib/departments";
import { DepartmentPicker } from "@/components/DepartmentPicker";
import { Alert, Badge, Button, Card, Field, PageHeader, SelectField, Spinner } from "@/components/ui";

export default function UsersPage() {
  const { orgId, can, session } = useOrg();
  const { user: me } = useSession();
  const manage = can("users.manage");
  // Only users who see all members may change who is responsible for which department.
  // The backend refuses department changes to anyone limited to own departments in any module.
  const manageDepartments = manage && session?.member_scope === "all" && session?.hr_scope === "all";
  const departments = useDepartments(orgId, true) ?? [];
  const [users, setUsers] = useState<OrgUser[] | null>(null);
  const [roles, setRoles] = useState<Role[]>([]);
  const [invitations, setInvitations] = useState<Invitation[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [u, r, i] = await Promise.all([
        api<OrgUser[]>("/org/users", { orgId }),
        api<Role[]>("/org/roles", { orgId }),
        manage ? api<Invitation[]>("/org/invitations", { orgId }) : Promise.resolve([]),
      ]);
      setUsers(u);
      setRoles(r);
      setInvitations(i);
    } catch (e) {
      setError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined));
    }
  }, [orgId, manage]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- fetching data from the API on mount is intended
    void load();
  }, [load]);

  const roleName = (key: string) => roles.find((r) => r.key === key)?.name ?? key;

  async function run(action: () => Promise<unknown>, success?: string) {
    setError(null);
    setNotice(null);
    try {
      await action();
      if (success) setNotice(success);
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined));
    }
  }

  return (
    <>
      <PageHeader title="Benutzer" description="Personen mit Zugang zu dieser Organisation und ihre Rollen." />
      <div className="mb-4 space-y-2">
        {error && <Alert>{error}</Alert>}
        {notice && <Alert tone="success">{notice}</Alert>}
      </div>

      {manage && roles.length > 0 && (
        <InviteForm
          roles={roles}
          onInvite={(email, role_key) =>
            run(
              () => api("/org/invitations", { method: "POST", orgId, body: { email, role_key } }),
              `Einladung an ${email} wurde verschickt.`,
            )
          }
        />
      )}

      {!users ? (
        <Spinner />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-line bg-slate-50 text-xs uppercase tracking-wide text-muted">
                <tr>
                  <th className="px-4 py-3 font-medium">Name</th>
                  <th className="px-4 py-3 font-medium">Rolle</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                  <th className="hidden px-4 py-3 font-medium md:table-cell">Abteilungen</th>
                  {manage && <th className="px-4 py-3 font-medium"><span className="sr-only">Aktionen</span></th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {users.map((u) => {
                  const isMe = u.user_id === me?.id;
                  return (
                    <tr key={u.membership_id}>
                      <td className="px-4 py-3">
                        <p className="font-medium text-ink">
                          {u.name} {isMe && <span className="text-muted">(du)</span>}
                        </p>
                        <p className="text-muted">{u.email}</p>
                      </td>
                      <td className="px-4 py-3">
                        {manage && !isMe ? (
                          <label>
                            <span className="sr-only">Rolle von {u.name}</span>
                            <select
                              className="h-9 rounded-lg border border-line bg-white px-2"
                              value={u.role_key}
                              onChange={(e) =>
                                run(
                                  () => api(`/org/users/${u.membership_id}`, {
                                    method: "PATCH", orgId, body: { role_key: e.target.value },
                                  }),
                                  `Rolle von ${u.name} geändert.`,
                                )
                              }
                            >
                              {roles.map((r) => (
                                <option key={r.key} value={r.key}>{r.name}</option>
                              ))}
                            </select>
                          </label>
                        ) : (
                          roleName(u.role_key)
                        )}
                      </td>
                      <td className="px-4 py-3">
                        {u.status === "active" ? <Badge tone="success">Aktiv</Badge> : <Badge tone="warning">Gesperrt</Badge>}
                      </td>
                      <td className="hidden px-4 py-3 md:table-cell">
                        <UserDepartments
                          user={u}
                          departments={departments}
                          editable={manageDepartments}
                          onSave={(ids) =>
                            run(
                              () => api(`/org/users/${u.membership_id}/departments`, {
                                method: "PUT", orgId, body: { department_ids: ids },
                              }),
                              `Abteilungen von ${u.name} gespeichert.`,
                            )
                          }
                        />
                      </td>
                      {manage && (
                        <td className="px-4 py-3 text-right">
                          {!isMe && (
                            <Button
                              size="sm"
                              variant={u.status === "active" ? "danger" : "secondary"}
                              onClick={() =>
                                run(
                                  () => api(`/org/users/${u.membership_id}`, {
                                    method: "PATCH", orgId,
                                    body: { status: u.status === "active" ? "suspended" : "active" },
                                  }),
                                  u.status === "active" ? `${u.name} wurde gesperrt.` : `${u.name} wurde entsperrt.`,
                                )
                              }
                            >
                              {u.status === "active" ? "Sperren" : "Entsperren"}
                            </Button>
                          )}
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {manage && invitations.length > 0 && (
        <section className="mt-8">
          <h2 className="mb-3 font-semibold">Offene Einladungen</h2>
          <Card>
            <ul className="divide-y divide-line">
              {invitations.map((i) => (
                <li key={i.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-sm">
                  <div>
                    <p className="font-medium">{i.email}</p>
                    <p className="text-muted">
                      {roleName(i.role_key)} · gültig bis {formatDateTime(i.expires_at)}
                    </p>
                  </div>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() =>
                      run(() => api(`/org/invitations/${i.id}`, { method: "DELETE", orgId }),
                        `Einladung an ${i.email} zurückgezogen.`)
                    }
                  >
                    <X className="size-4" aria-hidden /> Zurückziehen
                  </Button>
                </li>
              ))}
            </ul>
          </Card>
        </section>
      )}
    </>
  );
}

function InviteForm({ roles, onInvite }: {
  roles: Role[];
  onInvite: (email: string, roleKey: string) => Promise<void>;
}) {
  const [email, setEmail] = useState("");
  const [roleKey, setRoleKey] = useState(roles.find((r) => r.key === "mitarbeiter")?.key ?? roles[0].key);
  const [busy, setBusy] = useState(false);
  return (
    <Card className="mb-6 p-4">
      <form
        className="flex flex-col gap-3 sm:flex-row sm:items-end"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          await onInvite(email.trim(), roleKey);
          setEmail("");
          setBusy(false);
        }}
      >
        <Field className="flex-1" label="Person einladen" type="email" placeholder="name@beispiel.de"
          required value={email} onChange={(e) => setEmail(e.target.value)} />
        <SelectField className="sm:w-56" label="Rolle" value={roleKey} onChange={(e) => setRoleKey(e.target.value)}>
          {roles.map((r) => (
            <option key={r.key} value={r.key}>{r.name}</option>
          ))}
        </SelectField>
        <Button type="submit" loading={busy} disabled={!email.includes("@")}>
          <Mail className="size-4" aria-hidden /> Einladen
        </Button>
      </form>
    </Card>
  );
}

function UserDepartments({ user, departments, editable, onSave }: {
  user: OrgUser;
  departments: Department[];
  editable: boolean;
  onSave: (ids: string[]) => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState<string[]>(user.department_ids);
  const names = departments.filter((d) => user.department_ids.includes(d.id)).map((d) => d.name);
  if (!open) {
    return (
      <div className="flex flex-wrap items-center gap-2">
        <span className={names.length ? "" : "text-muted"}>{names.length ? names.join(", ") : "–"}</span>
        {editable && (
          <Button size="sm" variant="ghost" aria-label={`Abteilungen von ${user.name} bearbeiten`} onClick={() => {
            setValue(user.department_ids);
            setOpen(true);
          }}>
            Bearbeiten
          </Button>
        )}
      </div>
    );
  }
  return (
    <form className="space-y-2" onSubmit={async (e) => {
      e.preventDefault();
      await onSave(value);
      setOpen(false);
    }}>
      <DepartmentPicker
        legend={`Abteilungen von ${user.name}`}
        departments={departments.filter((d) => !d.archived_at || user.department_ids.includes(d.id))}
        value={value}
        onChange={setValue}
      />
      <div className="flex gap-2">
        <Button type="submit" size="sm">Speichern</Button>
        <Button type="button" size="sm" variant="secondary" onClick={() => setOpen(false)}>Abbrechen</Button>
      </div>
    </form>
  );
}

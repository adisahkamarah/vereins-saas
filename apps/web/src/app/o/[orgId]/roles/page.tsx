"use client";

import { useCallback, useEffect, useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { errorMessage, permissionLabels } from "@/lib/messages";
import { useOrg } from "@/lib/org";
import type { MemberScope, Role } from "@/lib/types";
import { PermissionPicker } from "@/components/PermissionPicker";
import { Alert, Badge, Button, Card, Field, PageHeader, SelectField, Spinner } from "@/components/ui";

export default function RolesPage() {
  const { orgId, can, session } = useOrg();
  const manage = can("roles.manage");
  // What the role holds, including permissions still waiting for this user's 2FA: the
  // backend lets holders hand those out (the receiver needs 2FA to use them).
  const grantable = [...(session?.permissions ?? []), ...(session?.mfa_pending_permissions ?? [])];
  const [roles, setRoles] = useState<Role[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const load = useCallback(async () => {
    try {
      setRoles(await api<Role[]>("/org/roles", { orgId }));
    } catch (e) {
      setError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined));
    }
  }, [orgId]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- fetching data from the API on mount is intended
    void load();
  }, [load]);

  async function run(action: () => Promise<unknown>, success: string) {
    setError(null);
    setNotice(null);
    try {
      await action();
      setNotice(success);
      await load();
      return true;
    } catch (e) {
      setError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined));
      return false;
    }
  }

  return (
    <>
      <PageHeader
        title="Rollen & Rechte"
        description="Standardrollen sind fest vorgegeben. Eigene Rollen kannst du frei zusammenstellen."
        actions={manage && !creating ? (
          <Button onClick={() => setCreating(true)}><Plus className="size-4" aria-hidden /> Neue Rolle</Button>
        ) : undefined}
      />
      <div className="mb-4 space-y-2">
        {error && <Alert>{error}</Alert>}
        {notice && <Alert tone="success">{notice}</Alert>}
      </div>

      {creating && (
        <RoleEditor
          title="Neue Rolle"
          grantable={grantable}
          onCancel={() => setCreating(false)}
          canWidenScope={session?.member_scope === "all"}
          onSave={async (name, permissions, member_scope) => {
            if (await run(() => api("/org/roles", { method: "POST", orgId, body: { name, permissions, member_scope } }),
              `Rolle „${name}“ angelegt.`)) setCreating(false);
          }}
        />
      )}

      {!roles ? <Spinner /> : (
        <div className="space-y-4">
          {roles.map((role) => (
            <RoleCard key={role.id} role={role} manage={manage} grantable={grantable}
              canWidenScope={session?.member_scope === "all"}
              onSave={(name, permissions, member_scope) => run(
                () => api(`/org/roles/${role.id}`, { method: "PATCH", orgId, body: { name, permissions, member_scope } }),
                `Rolle „${name}“ gespeichert.`)}
              onDelete={() => run(() => api(`/org/roles/${role.id}`, { method: "DELETE", orgId }),
                `Rolle „${role.name}“ gelöscht.`)}
            />
          ))}
        </div>
      )}
    </>
  );
}

function RoleCard({ role, manage, grantable, canWidenScope, onSave, onDelete }: {
  role: Role; manage: boolean; grantable: string[]; canWidenScope: boolean;
  onSave: (name: string, permissions: string[], scope: MemberScope) => Promise<boolean>;
  onDelete: () => Promise<boolean>;
}) {
  const [editing, setEditing] = useState(false);
  if (editing) {
    return (
      <RoleEditor title={`Rolle bearbeiten: ${role.name}`} initialName={role.name}
        initialPermissions={role.permissions} initialScope={role.member_scope} grantable={grantable}
        canWidenScope={canWidenScope}
        onCancel={() => setEditing(false)}
        onSave={async (n, p, s) => { if (await onSave(n, p, s)) setEditing(false); }} />
    );
  }
  return (
    <article aria-label={role.name}>
    <Card className="p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-center gap-2">
          <h2 className="font-semibold">{role.name}</h2>
          {role.is_system ? <Badge>Standardrolle</Badge> : <Badge tone="brand">Eigene Rolle</Badge>}
          {role.member_scope === "own_departments" && <Badge tone="warning">{scopeLabels.own_departments}</Badge>}
        </div>
        {manage && !role.is_system && (
          <div className="flex gap-2">
            <Button size="sm" variant="secondary" onClick={() => setEditing(true)}>Bearbeiten</Button>
            <Button size="sm" variant="danger" onClick={() => void onDelete()} aria-label={`Rolle ${role.name} löschen`}>
              <Trash2 className="size-4" aria-hidden />
            </Button>
          </div>
        )}
      </div>
      <ul className="mt-3 flex flex-wrap gap-1.5">
        {role.permissions.length === 0 && <li className="text-sm text-muted">Keine Rechte</li>}
        {role.permissions.map((p) => (
          <li key={p}><Badge>{permissionLabels[p] ?? p}</Badge></li>
        ))}
      </ul>
    </Card>
    </article>
  );
}

const scopeLabels: Record<MemberScope, string> = {
  all: "Alle Mitglieder",
  own_departments: "Nur Mitglieder der eigenen Abteilungen",
};

function RoleEditor({ title, initialName = "", initialPermissions = [], initialScope, grantable, canWidenScope, onSave, onCancel }: {
  title: string; initialName?: string; initialPermissions?: string[]; initialScope?: MemberScope;
  grantable: string[]; canWidenScope: boolean;
  onSave: (name: string, permissions: string[], scope: MemberScope) => Promise<void>; onCancel: () => void;
}) {
  const [name, setName] = useState(initialName);
  const [perms, setPerms] = useState<string[]>(initialPermissions);
  const [scope, setScope] = useState<MemberScope>(initialScope ?? (canWidenScope ? "all" : "own_departments"));
  const [busy, setBusy] = useState(false);
  return (
    <Card className="mb-4 border-brand-100 p-5">
      <form className="space-y-5" onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        await onSave(name.trim(), perms, scope);
        setBusy(false);
      }}>
        <h2 className="font-semibold">{title}</h2>
        <Field label="Name der Rolle" required maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />
        <PermissionPicker value={perms} onChange={setPerms} grantable={grantable} />
        <SelectField label="Zugriff auf Mitglieder" value={scope} onChange={(e) => setScope(e.target.value as MemberScope)}>
          <option value="all" disabled={!canWidenScope}>{scopeLabels.all}</option>
          <option value="own_departments">{scopeLabels.own_departments}</option>
        </SelectField>
        <div className="flex gap-2">
          <Button type="submit" loading={busy} disabled={!name.trim()}>Speichern</Button>
          <Button type="button" variant="secondary" onClick={onCancel}>Abbrechen</Button>
        </div>
      </form>
    </Card>
  );
}

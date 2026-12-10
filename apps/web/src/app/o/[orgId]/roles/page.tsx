"use client";

import { useCallback, useEffect, useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { errorMessage, permissionLabels } from "@/lib/messages";
import { useOrg } from "@/lib/org";
import type { Role } from "@/lib/types";
import { PermissionPicker } from "@/components/PermissionPicker";
import { Alert, Badge, Button, Card, Field, PageHeader, Spinner } from "@/components/ui";

export default function RolesPage() {
  const { orgId, can, session } = useOrg();
  const manage = can("roles.manage");
  const grantable = session?.permissions ?? [];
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
          onSave={async (name, permissions) => {
            if (await run(() => api("/org/roles", { method: "POST", orgId, body: { name, permissions } }),
              `Rolle „${name}“ angelegt.`)) setCreating(false);
          }}
        />
      )}

      {!roles ? <Spinner /> : (
        <div className="space-y-4">
          {roles.map((role) => (
            <RoleCard key={role.id} role={role} manage={manage} grantable={grantable}
              onSave={(name, permissions) => run(
                () => api(`/org/roles/${role.id}`, { method: "PATCH", orgId, body: { name, permissions } }),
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

function RoleCard({ role, manage, grantable, onSave, onDelete }: {
  role: Role; manage: boolean; grantable: string[];
  onSave: (name: string, permissions: string[]) => Promise<boolean>;
  onDelete: () => Promise<boolean>;
}) {
  const [editing, setEditing] = useState(false);
  if (editing) {
    return (
      <RoleEditor title={`Rolle bearbeiten: ${role.name}`} initialName={role.name}
        initialPermissions={role.permissions} grantable={grantable}
        onCancel={() => setEditing(false)}
        onSave={async (n, p) => { if (await onSave(n, p)) setEditing(false); }} />
    );
  }
  return (
    <article aria-label={role.name}>
    <Card className="p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-center gap-2">
          <h2 className="font-semibold">{role.name}</h2>
          {role.is_system ? <Badge>Standardrolle</Badge> : <Badge tone="brand">Eigene Rolle</Badge>}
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

function RoleEditor({ title, initialName = "", initialPermissions = [], grantable, onSave, onCancel }: {
  title: string; initialName?: string; initialPermissions?: string[]; grantable: string[];
  onSave: (name: string, permissions: string[]) => Promise<void>; onCancel: () => void;
}) {
  const [name, setName] = useState(initialName);
  const [perms, setPerms] = useState<string[]>(initialPermissions);
  const [busy, setBusy] = useState(false);
  return (
    <Card className="mb-4 border-brand-100 p-5">
      <form className="space-y-5" onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        await onSave(name.trim(), perms);
        setBusy(false);
      }}>
        <h2 className="font-semibold">{title}</h2>
        <Field label="Name der Rolle" required maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />
        <PermissionPicker value={perms} onChange={setPerms} grantable={grantable} />
        <div className="flex gap-2">
          <Button type="submit" loading={busy} disabled={!name.trim()}>Speichern</Button>
          <Button type="button" variant="secondary" onClick={onCancel}>Abbrechen</Button>
        </div>
      </form>
    </Card>
  );
}

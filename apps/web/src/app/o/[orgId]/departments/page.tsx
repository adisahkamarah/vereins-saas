"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { errorMessage } from "@/lib/messages";
import { useOrg } from "@/lib/org";
import type { Department } from "@/lib/types";
import { departmentTree } from "@/components/DepartmentPicker";
import { Alert, Badge, Button, Card, EmptyState, Field, PageHeader, SelectField, Spinner } from "@/components/ui";

export default function DepartmentsPage() {
  const { orgId, can } = useOrg();
  const manage = can("departments.manage");
  const [deps, setDeps] = useState<Department[] | null>(null);
  const [name, setName] = useState("");
  const [parent, setParent] = useState("");
  const [editing, setEditing] = useState<{ id: string; name: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setDeps(await api<Department[]>("/org/departments?include_archived=true", { orgId }));
    } catch (e) {
      setError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined));
    }
  }, [orgId]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- fetching data from the API on mount is intended
    void load();
  }, [load]);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      await load();
      return true;
    } catch (e) {
      setError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined));
      return false;
    } finally {
      setBusy(false);
    }
  }

  const active = (deps ?? []).filter((d) => !d.archived_at);

  return (
    <div className="max-w-2xl">
      <PageHeader title="Abteilungen" description="Abteilungen, Sparten und Teams. Unterabteilungen sind möglich." />
      {error && (
        <div className="mb-4">
          <Alert>{error}</Alert>
        </div>
      )}
      {manage && (
        <Card className="mb-4 p-4">
          <form
            className="grid gap-3 sm:grid-cols-5 sm:items-end"
            onSubmit={async (e) => {
              e.preventDefault();
              const ok = await run(() =>
                api("/org/departments", {
                  method: "POST",
                  orgId,
                  body: { name: name.trim(), parent_id: parent || null },
                }),
              );
              if (ok) setName("");
            }}
          >
            <Field label="Neue Abteilung" className="sm:col-span-2" maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
            <SelectField label="Gehört zu" className="sm:col-span-2" value={parent} onChange={(e) => setParent(e.target.value)}>
              <option value="">Keine (oberste Ebene)</option>
              {departmentTree(active).map(({ dep, depth }) => (
                <option key={dep.id} value={dep.id}>
                  {"  ".repeat(depth)}
                  {dep.name}
                </option>
              ))}
            </SelectField>
            <Button type="submit" loading={busy} disabled={!name.trim()}>
              Hinzufügen
            </Button>
          </form>
        </Card>
      )}
      {!deps ? (
        !error && <Spinner />
      ) : deps.length === 0 ? (
        <EmptyState title="Noch keine Abteilungen" />
      ) : (
        <Card>
          <ul className="divide-y divide-line">
            {departmentTree(deps).map(({ dep: d, depth }) => (
              <li key={d.id} className="flex items-center justify-between gap-3 px-4 py-3" style={{ paddingLeft: 16 + depth * 24 }}>
                {editing?.id === d.id ? (
                  <form
                    className="flex flex-1 items-end gap-2"
                    onSubmit={async (e) => {
                      e.preventDefault();
                      const ok = await run(() =>
                        api(`/org/departments/${d.id}`, { method: "PATCH", orgId, body: { name: editing.name.trim() } }),
                      );
                      if (ok) setEditing(null);
                    }}
                  >
                    <Field label="Name" className="flex-1" maxLength={200} value={editing.name} onChange={(e) => setEditing({ id: d.id, name: e.target.value })} />
                    <Button type="submit" size="sm" loading={busy} disabled={!editing.name.trim()}>
                      Speichern
                    </Button>
                    <Button type="button" size="sm" variant="secondary" onClick={() => setEditing(null)}>
                      Abbrechen
                    </Button>
                  </form>
                ) : (
                  <>
                    <span className={d.archived_at ? "text-muted" : "font-medium"}>
                      {d.name} {d.archived_at && <Badge>archiviert</Badge>}
                    </span>
                    {manage && (
                      <span className="flex gap-2">
                        {!d.archived_at && (
                          <Button size="sm" variant="ghost" onClick={() => setEditing({ id: d.id, name: d.name })}>
                            Umbenennen
                          </Button>
                        )}
                        <Button
                          size="sm"
                          variant="secondary"
                          disabled={busy}
                          onClick={() => run(() => api(`/org/departments/${d.id}`, { method: "PATCH", orgId, body: { archived: !d.archived_at } }))}
                        >
                          {d.archived_at ? "Wiederherstellen" : "Archivieren"}
                        </Button>
                      </span>
                    )}
                  </>
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}

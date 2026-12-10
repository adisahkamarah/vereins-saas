"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ArrowLeft } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { errorMessage } from "@/lib/messages";
import type { Category } from "@/lib/members";
import { useOrg } from "@/lib/org";
import { Alert, Badge, Button, Card, EmptyState, Field, PageHeader, Spinner } from "@/components/ui";

export default function CategoriesPage() {
  const { orgId, can } = useOrg();
  const manage = can("members.manage");
  const [cats, setCats] = useState<Category[] | null>(null);
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<{ id: string; name: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setCats(await api<Category[]>("/org/membership-categories?include_archived=true", { orgId }));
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

  const patch = (id: string, body: object) =>
    run(() => api(`/org/membership-categories/${id}`, { method: "PATCH", orgId, body }));

  return (
    <div className="max-w-2xl">
      <Link href={`/o/${orgId}/members`} className="mb-4 inline-flex items-center gap-1 text-sm text-muted hover:text-ink">
        <ArrowLeft className="size-4" aria-hidden /> Alle Mitglieder
      </Link>
      <PageHeader title="Mitgliedskategorien" description="Zum Beispiel Erwachsene, Jugend, Familie oder passiv." />
      {error && (
        <div className="mb-4">
          <Alert>{error}</Alert>
        </div>
      )}
      {manage && (
        <Card className="mb-4 p-4">
          <form
            className="flex items-end gap-2"
            onSubmit={async (e) => {
              e.preventDefault();
              const ok = await run(() =>
                api("/org/membership-categories", { method: "POST", orgId, body: { name: name.trim() } }),
              );
              if (ok) setName("");
            }}
          >
            <Field label="Neue Kategorie" className="flex-1" maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />
            <Button type="submit" loading={busy} disabled={!name.trim()}>
              Hinzufügen
            </Button>
          </form>
        </Card>
      )}
      {!cats ? (
        !error && <Spinner />
      ) : cats.length === 0 ? (
        <EmptyState title="Noch keine Kategorien" />
      ) : (
        <Card>
          <ul className="divide-y divide-line">
            {cats.map((c) => (
              <li key={c.id} className="flex items-center justify-between gap-3 px-4 py-3">
                {editing?.id === c.id ? (
                  <form
                    className="flex flex-1 items-end gap-2"
                    onSubmit={async (e) => {
                      e.preventDefault();
                      if (await patch(c.id, { name: editing.name.trim() })) setEditing(null);
                    }}
                  >
                    <Field
                      label="Name"
                      className="flex-1"
                      maxLength={100}
                      value={editing.name}
                      onChange={(e) => setEditing({ id: c.id, name: e.target.value })}
                    />
                    <Button type="submit" size="sm" loading={busy} disabled={!editing.name.trim()}>
                      Speichern
                    </Button>
                    <Button type="button" size="sm" variant="secondary" onClick={() => setEditing(null)}>
                      Abbrechen
                    </Button>
                  </form>
                ) : (
                  <>
                    <span className={c.archived_at ? "text-muted" : "font-medium"}>
                      {c.name} {c.archived_at && <Badge>archiviert</Badge>}
                    </span>
                    {manage && (
                      <span className="flex gap-2">
                        {!c.archived_at && (
                          <Button size="sm" variant="ghost" onClick={() => setEditing({ id: c.id, name: c.name })}>
                            Umbenennen
                          </Button>
                        )}
                        <Button size="sm" variant="secondary" disabled={busy} onClick={() => patch(c.id, { archived: !c.archived_at })}>
                          {c.archived_at ? "Wiederherstellen" : "Archivieren"}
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

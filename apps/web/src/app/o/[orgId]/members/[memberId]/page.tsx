"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ArrowLeft } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { errorMessage } from "@/lib/messages";
import {
  type Category,
  formatDate,
  formFromMember,
  formPayload,
  type Member,
  statusLabels,
  statusTone,
} from "@/lib/members";
import { useOrg } from "@/lib/org";
import { useDepartments } from "@/lib/departments";
import type { Department } from "@/lib/types";
import { MemberForm } from "@/components/members/MemberForm";
import { type StatusChange, StatusActions } from "@/components/members/StatusActions";
import { Alert, Badge, Button, Card, PageHeader, Spinner } from "@/components/ui";

export default function MemberPage() {
  const { orgId, can, session } = useOrg();
  const { memberId } = useParams<{ memberId: string }>();
  const loadedDepartments = useDepartments(orgId, true);
  const allDepartments = loadedDepartments ?? [];
  const manage = can("members.manage");
  const [member, setMember] = useState<Member | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState(0);

  const load = useCallback(async () => {
    try {
      const [m, cats] = await Promise.all([
        api<Member>(`/org/members/${memberId}`, { orgId }),
        api<Category[]>("/org/membership-categories?include_archived=true", { orgId }),
      ]);
      setMember(m);
      // Archived categories only when this member still has one.
      setCategories(cats.filter((c) => !c.archived_at || c.id === m.category_id));
    } catch (e) {
      setError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined));
    }
  }, [orgId, memberId]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- fetching data from the API on mount is intended
    void load();
  }, [load]);

  async function run(action: () => Promise<Member>, success: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const m = await action();
      setMember(m);
      setVersion((v) => v + 1); // reset the form to the saved values
      setNotice(success);
    } catch (e) {
      setError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined));
    } finally {
      setBusy(false);
    }
  }

  const back = (
    <Link href={`/o/${orgId}/members`} className="mb-4 inline-flex items-center gap-1 text-sm text-muted hover:text-ink">
      <ArrowLeft className="size-4" aria-hidden /> Alle Mitglieder
    </Link>
  );

  if (!member || loadedDepartments === null) {
    return (
      <>
        {back}
        {error ? <Alert>{error}</Alert> : <Spinner />}
      </>
    );
  }

  const archived = !!member.archived_at;
  const scope = session?.scope_department_ids ?? null;
  // Choosable: active departments plus the member's current ones, limited to the user's scope.
  const choosable: Department[] = allDepartments.filter(
    (d) =>
      (!d.archived_at || member.departments.some((md) => md.id === d.id)) && (!scope || scope.includes(d.id)),
  );
  const initialForm = formFromMember(member);
  // Departments outside the user's scope are kept by the server and not shown as choices.
  if (scope) initialForm.department_ids = initialForm.department_ids.filter((id) => scope.includes(id));
  return (
    <div className="max-w-3xl">
      {back}
      <PageHeader
        title={`${member.first_name} ${member.last_name}`}
        description={member.member_number ? `Mitgliedsnummer ${member.member_number}` : undefined}
        actions={<Badge tone={statusTone[member.status]}>{statusLabels[member.status]}</Badge>}
      />
      <div className="mb-4 space-y-2">
        {error && <Alert>{error}</Alert>}
        {notice && <Alert tone="success">{notice}</Alert>}
        {archived && <Alert tone="info">Dieses Mitglied ist archiviert und kann nicht bearbeitet werden.</Alert>}
      </div>

      <Card className="mb-6 p-6">
        <h2 className="mb-3 text-base font-semibold">Status</h2>
        <dl className="mb-4 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-3">
          <div>
            <dt className="text-muted">Eintritt</dt>
            <dd>{formatDate(member.entry_date) || "–"}</dd>
          </div>
          <div>
            <dt className="text-muted">Austritt</dt>
            <dd>{formatDate(member.exit_date) || "–"}</dd>
          </div>
          {member.exit_reason && (
            <div>
              <dt className="text-muted">Austrittsgrund</dt>
              <dd>{member.exit_reason}</dd>
            </div>
          )}
        </dl>
        {manage && !archived && (
          <StatusActions
            key={member.status}
            current={member.status}
            busy={busy}
            onChange={(change: StatusChange) =>
              run(
                () => api<Member>(`/org/members/${member.id}/status`, { method: "POST", orgId, body: change }),
                `Status geändert: ${statusLabels[change.status]}.`,
              )
            }
          />
        )}
        {manage && member.status === "beendet" && (
          <div className="mt-4">
            {archived ? (
              <Button
                size="sm"
                variant="secondary"
                loading={busy}
                onClick={() =>
                  run(() => api<Member>(`/org/members/${member.id}/unarchive`, { method: "POST", orgId }), "Mitglied wiederhergestellt.")
                }
              >
                Wiederherstellen
              </Button>
            ) : (
              <Button
                size="sm"
                variant="secondary"
                loading={busy}
                onClick={() =>
                  run(() => api<Member>(`/org/members/${member.id}/archive`, { method: "POST", orgId }), "Mitglied archiviert.")
                }
              >
                Archivieren
              </Button>
            )}
          </div>
        )}
      </Card>

      <Card className="p-6">
        {manage && !archived ? (
          <MemberForm
            key={version}
            initial={initialForm}
            categories={categories}
            departments={choosable}
            submitLabel="Änderungen speichern"
            busy={busy}
            onSubmit={(values) => {
              const body = formPayload(values, initialForm);
              if (Object.keys(body).length === 0) {
                setNotice("Keine Änderungen.");
                return;
              }
              void run(
                () => api<Member>(`/org/members/${member.id}`, { method: "PATCH", orgId, body }),
                "Änderungen gespeichert.",
              );
            }}
          />
        ) : (
          <ReadOnly member={member} />
        )}
      </Card>
    </div>
  );
}

function ReadOnly({ member: m }: { member: Member }) {
  const rows: [string, string | null][] = [
    ["Anrede", m.salutation],
    ["Vorname", m.first_name],
    ["Nachname", m.last_name],
    ["Geburtsdatum", formatDate(m.birth_date)],
    ["E-Mail", m.email],
    ["Telefon", m.phone],
    ["Adresse", [m.street, [m.postal_code, m.city].filter(Boolean).join(" "), m.country].filter(Boolean).join(", ")],
    ["Kategorie", m.category_name],
    ["Abteilungen", m.departments.map((d) => d.name).join(", ")],
    ["Notizen", m.notes],
  ];
  return (
    <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
      {rows.map(([label, value]) => (
        <div key={label}>
          <dt className="text-muted">{label}</dt>
          <dd className="whitespace-pre-line">{value || "–"}</dd>
        </div>
      ))}
    </dl>
  );
}

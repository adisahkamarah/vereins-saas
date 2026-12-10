"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Building, Shield, Users } from "lucide-react";
import { api } from "@/lib/api";
import { auditActions } from "@/lib/messages";
import { formatDateTime } from "@/lib/format";
import { useOrg } from "@/lib/org";
import type { Dashboard } from "@/lib/types";
import { Alert, Card, PageHeader, Spinner } from "@/components/ui";

function Stat({ label, value, icon: Icon, href }: {
  label: string; value: number; icon: React.ComponentType<{ className?: string }>; href?: string;
}) {
  const body = (
    <Card className="flex items-center gap-4 p-5">
      <span className="flex size-10 items-center justify-center rounded-lg bg-brand-50 text-brand-600">
        <Icon className="size-5" aria-hidden />
      </span>
      <div>
        <p className="text-2xl font-semibold tabular-nums">{value}</p>
        <p className="text-sm text-muted">{label}</p>
      </div>
    </Card>
  );
  return href ? <Link href={href} className="block hover:opacity-90">{body}</Link> : body;
}

export default function DashboardPage() {
  const { orgId, session, can } = useOrg();
  const [data, setData] = useState<Dashboard | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    api<Dashboard>("/org/dashboard", { orgId }).then(setData).catch(() => setFailed(true));
  }, [orgId]);

  return (
    <>
      <PageHeader title={session?.org.name ?? "Übersicht"} description="Übersicht deiner Organisation" />
      {failed && <Alert>Die Übersicht konnte nicht geladen werden.</Alert>}
      {!data && !failed && <Spinner />}
      {data && (
        <div className="space-y-8">
          <div className="grid gap-4 sm:grid-cols-3">
            <Stat label="Aktive Benutzer" value={data.active_users} icon={Users}
              href={can("roles.read") ? `/o/${orgId}/users` : undefined} />
            <Stat label="Rollen" value={data.roles} icon={Shield}
              href={can("roles.read") ? `/o/${orgId}/roles` : undefined} />
            <Stat label="Abteilungen" value={data.departments} icon={Building} />
          </div>

          <div className="grid gap-6 lg:grid-cols-3">
            <Card className="p-5 lg:col-span-2">
              <h2 className="font-semibold">Letzte Aktivitäten</h2>
              {data.recent_activity === null ? (
                <p className="mt-3 text-sm text-muted">Das Änderungsprotokoll ist für deine Rolle nicht freigegeben.</p>
              ) : data.recent_activity.length === 0 ? (
                <p className="mt-3 text-sm text-muted">Noch keine Aktivitäten.</p>
              ) : (
                <ul className="mt-3 divide-y divide-line">
                  {data.recent_activity.map((e) => (
                    <li key={e.id} className="flex items-center justify-between py-2.5 text-sm">
                      <span>{auditActions[`${e.entity}:${e.action}`] ?? `${e.entity} ${e.action}`}</span>
                      <time className="text-muted" dateTime={e.at}>{formatDateTime(e.at)}</time>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
            <Card className="p-5">
              <h2 className="font-semibold">Als Nächstes verfügbar</h2>
              <ul className="mt-3 space-y-2 text-sm text-muted">
                <li>Mitgliederverwaltung mit Beiträgen</li>
                <li>SEPA-Lastschriften</li>
                <li>Vergütung von Übungsleitern und Minijobbern</li>
                <li>Dokumente mit Ablauferinnerungen</li>
              </ul>
            </Card>
          </div>
        </div>
      )}
    </>
  );
}

"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ChevronRight, Plus } from "lucide-react";
import { api } from "@/lib/api";
import { legalForms } from "@/lib/messages";
import type { MyOrg } from "@/lib/types";
import { Alert, Badge, Button, Card, EmptyState, PageHeader, Spinner } from "@/components/ui";

export default function OrgSelectPage() {
  const [orgs, setOrgs] = useState<MyOrg[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    api<MyOrg[]>("/orgs").then(setOrgs).catch(() => setFailed(true));
  }, []);

  return (
    <>
      <PageHeader
        title="Organisation auswählen"
        description="Wähle die Organisation, die du verwalten möchtest."
        actions={
          <Link href="/orgs/new">
            <Button>
              <Plus className="size-4" aria-hidden /> Neue Organisation
            </Button>
          </Link>
        }
      />
      {failed && <Alert>Die Organisationen konnten nicht geladen werden.</Alert>}
      {!orgs && !failed && <Spinner />}
      {orgs && orgs.length === 0 && (
        <EmptyState title="Noch keine Organisation">
          Lege deinen Verein an oder lass dich von deinem Vorstand einladen.
        </EmptyState>
      )}
      {orgs && orgs.length > 0 && (
        <ul className="grid gap-3 sm:grid-cols-2">
          {orgs.map(({ org, role_name }) => (
            <li key={org.id}>
              <Link href={`/o/${org.id}`} className="group block">
                <Card className="flex items-center justify-between p-4 transition-shadow group-hover:shadow-md">
                  <div>
                    <p className="font-medium text-ink">{org.name}</p>
                    <p className="mt-0.5 text-sm text-muted">{legalForms[org.legal_form] ?? org.legal_form}</p>
                    <div className="mt-2">
                      <Badge tone="brand">{role_name}</Badge>
                    </div>
                  </div>
                  <ChevronRight className="size-5 text-muted group-hover:text-ink" aria-hidden />
                </Card>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

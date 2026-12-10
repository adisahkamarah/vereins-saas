"use client";

import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { errorMessage } from "@/lib/messages";
import { useOrg } from "@/lib/org";
import { OrgForm } from "@/components/OrgForm";
import { Alert, Card, PageHeader } from "@/components/ui";

export default function SettingsPage() {
  const { orgId, session, can, reload } = useOrg();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  if (!can("org.manage")) {
    return <Alert>Dafür fehlen dir die Rechte.</Alert>;
  }

  return (
    <div className="max-w-xl">
      <PageHeader title="Einstellungen" description="Stammdaten der Organisation" />
      <Card className="p-6">
        <div className="mb-4 space-y-2">
          {error && <Alert>{error}</Alert>}
          {saved && <Alert tone="success">Änderungen gespeichert.</Alert>}
        </div>
        <OrgForm
          initial={session?.org}
          extended
          submitLabel="Speichern"
          busy={busy}
          onSubmit={async (values) => {
            setBusy(true);
            setError(null);
            setSaved(false);
            try {
              await api("/org", { method: "PATCH", orgId, body: values });
              await reload();
              setSaved(true);
            } catch (e) {
              setError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined));
            } finally {
              setBusy(false);
            }
          }}
        />
      </Card>
    </div>
  );
}

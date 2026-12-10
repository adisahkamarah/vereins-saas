"use client";

import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { errorMessage } from "@/lib/messages";
import { useOrg } from "@/lib/org";
import { ModuleSettings } from "@/components/ModuleSettings";
import { OrgForm } from "@/components/OrgForm";
import { Alert, Card, PageHeader } from "@/components/ui";

export default function SettingsPage() {
  const { orgId, session, can, reload } = useOrg();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [modulesBusy, setModulesBusy] = useState(false);
  const [modulesError, setModulesError] = useState<string | null>(null);
  // Shown while saving, so the switch reacts at once; replaced by the server's answer.
  const [pendingModules, setPendingModules] = useState<string[] | null>(null);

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
      <Card className="mt-6 p-6">
        <h2 className="mb-1 text-base font-semibold">Module</h2>
        <p className="mb-4 text-sm text-muted">
          Schalte Funktionen ein, die deine Organisation braucht. Ausgeschaltete Module sind für alle gesperrt.
        </p>
        {modulesError && (
          <div className="mb-4">
            <Alert>{modulesError}</Alert>
          </div>
        )}
        <ModuleSettings
          enabled={pendingModules ?? session?.org.enabled_modules ?? []}
          disabled={modulesBusy || !session}
          onChange={async (next) => {
            setModulesBusy(true);
            setModulesError(null);
            setPendingModules(next);
            try {
              await api("/org", { method: "PATCH", orgId, body: { enabled_modules: next } });
              await reload();
            } catch (e) {
              setModulesError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined));
            } finally {
              setPendingModules(null);
              setModulesBusy(false);
            }
          }}
        />
      </Card>
    </div>
  );
}

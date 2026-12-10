"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { errorMessage } from "@/lib/messages";
import type { Org } from "@/lib/types";
import { OrgForm } from "@/components/OrgForm";
import { Alert, Card, PageHeader } from "@/components/ui";

export default function NewOrgPage() {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  return (
    <div className="mx-auto max-w-lg">
      <PageHeader title="Neue Organisation" description="Du wirst automatisch als Vorstand eingetragen." />
      <Card className="p-6">
        {error && (
          <div className="mb-4">
            <Alert>{error}</Alert>
          </div>
        )}
        <OrgForm
          submitLabel="Organisation anlegen"
          busy={busy}
          onSubmit={async (values) => {
            setBusy(true);
            setError(null);
            try {
              const org = await api<Org>("/orgs", {
                method: "POST",
                // No enabled_modules: the backend picks the defaults for the legal form.
                body: values,
              });
              router.push(`/o/${org.id}`);
            } catch (e) {
              setError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined));
              setBusy(false);
            }
          }}
        />
      </Card>
    </div>
  );
}

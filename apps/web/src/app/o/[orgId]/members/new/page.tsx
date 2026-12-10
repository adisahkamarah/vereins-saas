"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { errorMessage } from "@/lib/messages";
import { type Category, emptyForm, formPayload, type Member } from "@/lib/members";
import { useOrg } from "@/lib/org";
import { MemberForm } from "@/components/members/MemberForm";
import { Alert, Card, PageHeader } from "@/components/ui";

export default function NewMemberPage() {
  const { orgId, can } = useOrg();
  const router = useRouter();
  const [categories, setCategories] = useState<Category[]>([]);
  const [status, setStatus] = useState<"aktiv" | "antrag">("aktiv");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Category[]>("/org/membership-categories", { orgId }).then(setCategories).catch(() => {});
  }, [orgId]);

  if (!can("members.manage")) return <Alert>Dafür fehlen dir die Rechte.</Alert>;

  return (
    <div className="max-w-3xl">
      <PageHeader title="Mitglied anlegen" />
      <Card className="p-6">
        {error && (
          <div className="mb-4">
            <Alert>{error}</Alert>
          </div>
        )}
        <fieldset className="mb-6 space-y-2">
          <legend className="text-sm font-semibold text-ink">Art</legend>
          <div className="flex gap-6 text-sm">
            <label className="flex items-center gap-2">
              <input type="radio" name="status" checked={status === "aktiv"} onChange={() => setStatus("aktiv")} />
              Aktives Mitglied
            </label>
            <label className="flex items-center gap-2">
              <input type="radio" name="status" checked={status === "antrag"} onChange={() => setStatus("antrag")} />
              Aufnahmeantrag
            </label>
          </div>
        </fieldset>
        <MemberForm
          initial={emptyForm()}
          categories={categories}
          submitLabel="Mitglied anlegen"
          showNumberHint
          busy={busy}
          onCancel={() => router.push(`/o/${orgId}/members`)}
          onSubmit={async (values) => {
            setBusy(true);
            setError(null);
            try {
              const m = await api<Member>("/org/members", {
                method: "POST",
                orgId,
                body: { ...formPayload(values), status },
              });
              router.push(`/o/${orgId}/members/${m.id}`);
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

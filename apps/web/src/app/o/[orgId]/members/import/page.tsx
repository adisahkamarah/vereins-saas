"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ArrowLeft, Upload } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { errorMessage } from "@/lib/messages";
import {
  checkFile,
  formatBytes,
  type ImportListItem,
  importStatusLabels,
  importStatusTone,
  uploadImport,
} from "@/lib/imports";
import { useOrg } from "@/lib/org";
import { Alert, Badge, Button, Card, EmptyState, PageHeader, Spinner } from "@/components/ui";

export default function ImportPage() {
  const { orgId, can, session } = useOrg();
  const router = useRouter();
  const allowed = can("members.import") && session?.member_scope === "all";
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [imports, setImports] = useState<ImportListItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!allowed) return;
    api<ImportListItem[]>("/org/imports", { orgId })
      .then(setImports)
      .catch((e) => setError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined)));
  }, [orgId, allowed]);

  async function upload(e: React.FormEvent) {
    e.preventDefault();
    if (!file) return;
    const problem = checkFile(file);
    if (problem) {
      setError(errorMessage(problem));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const job = await uploadImport(orgId, file);
      router.push(`/o/${orgId}/members/import/${job.id}`);
    } catch (e) {
      setError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined));
      setBusy(false);
    }
  }

  return (
    <div className="max-w-4xl">
      <Link href={`/o/${orgId}/members`} className="mb-4 inline-flex items-center gap-1 text-sm text-muted hover:text-ink">
        <ArrowLeft className="size-4" aria-hidden /> Alle Mitglieder
      </Link>
      <PageHeader
        title="Mitglieder importieren"
        description="Eine Mitgliederliste als CSV-Datei hochladen, prüfen und übernehmen."
      />
      {!session ? (
        <Spinner />
      ) : !allowed ? (
        <Alert>
          {can("members.import")
            ? errorMessage("import_requires_all_members_scope")
            : "Zum Importieren fehlen dir die Rechte. Das Recht „Mitglieder importieren“ hat standardmäßig der Vorstand."}
        </Alert>
      ) : (
        <div className="space-y-6">
          <Card className="p-4">
            <form onSubmit={upload} className="space-y-4">
              <div>
                <label htmlFor="import-file" className="block text-sm font-medium text-ink">
                  CSV-Datei
                </label>
                <input
                  ref={input}
                  id="import-file"
                  type="file"
                  accept=".csv,text/csv"
                  onChange={(e) => {
                    setFile(e.target.files?.[0] ?? null);
                    setError(null);
                  }}
                  className="mt-1.5 block w-full text-sm file:mr-3 file:rounded-lg file:border file:border-line file:bg-white file:px-3 file:py-2 file:text-sm file:font-medium hover:file:bg-slate-50"
                />
                {file && (
                  <p className="mt-1 text-xs text-muted">
                    {file.name}, {formatBytes(file.size)}
                  </p>
                )}
              </div>
              {error && <Alert>{error}</Alert>}
              <Button type="submit" disabled={!file} loading={busy}>
                <Upload className="size-4" aria-hidden />
                Hochladen und weiter
              </Button>
            </form>
            <div className="mt-4 border-t border-line pt-4 text-sm text-muted">
              <p className="font-medium text-ink">So klappt es am besten</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-5">
                <li>Erste Zeile mit Spaltenüberschriften, zum Beispiel Vorname, Nachname, Geburtsdatum, PLZ, Ort.</li>
                <li>Aus Excel: „Speichern unter“ und „CSV (Trennzeichen-getrennt)“ oder „CSV UTF-8“ wählen.</li>
                <li>Höchstens 5 MB und 5.000 Zeilen. Datumsangaben als TT.MM.JJJJ.</li>
                <li>Noch wird nichts übernommen: Du siehst vorher eine Vorschau mit allen Fehlern und Duplikaten.</li>
                <li>Die hochgeladene Datei wird nach 30 Tagen automatisch gelöscht.</li>
              </ul>
            </div>
          </Card>

          <section>
            <h2 className="mb-2 font-medium text-ink">Bisherige Importe</h2>
            {!imports ? (
              !error && <Spinner />
            ) : imports.length === 0 ? (
              <EmptyState title="Noch keine Importe" />
            ) : (
              <Card className="overflow-hidden">
                <ul className="divide-y divide-line text-sm">
                  {imports.map((j) => (
                    <li key={j.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
                      <div>
                        <Link
                          href={`/o/${orgId}/members/import/${j.id}`}
                          className="font-medium text-ink hover:text-brand-700 hover:underline"
                        >
                          {j.file_name}
                        </Link>
                        <span className="block text-xs text-muted">
                          {formatDateTime(j.created_at)} · {j.row_count} Zeilen
                          {j.summary?.created != null && ` · ${j.summary.created} angelegt`}
                        </span>
                      </div>
                      <Badge tone={importStatusTone[j.status]}>{importStatusLabels[j.status]}</Badge>
                    </li>
                  ))}
                </ul>
              </Card>
            )}
          </section>
        </div>
      )}
    </div>
  );
}

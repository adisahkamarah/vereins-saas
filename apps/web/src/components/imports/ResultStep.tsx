"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Download } from "lucide-react";
import { api } from "@/lib/api";
import type { ImportJob, ImportRowPage } from "@/lib/imports";
import { rowName } from "@/lib/imports";
import { Alert, Button, Card } from "@/components/ui";
import { SummaryTiles } from "./PreviewStep";

/** Step 4: what the import did, links to the new members and the error report. */
export function ResultStep({
  job,
  orgId,
  onDownload,
}: {
  job: ImportJob;
  orgId: string;
  onDownload: () => void;
}) {
  const s = job.summary!;
  const created = s.created ?? 0;
  const notImported = (s.rejected ?? 0) + (s.skipped_duplicates ?? 0) + (s.skipped_by_choice ?? 0);
  const [rows, setRows] = useState<ImportRowPage | null>(null);

  useEffect(() => {
    if (job.purged || created === 0) return;
    api<ImportRowPage>(`/org/imports/${job.id}/rows?only=create&page_size=200`, { orgId })
      .then(setRows)
      .catch(() => {});
  }, [job.id, job.purged, orgId, created]);

  return (
    <div className="space-y-4">
      <Alert tone="success">
        Import abgeschlossen: {created} {created === 1 ? "Mitglied wurde" : "Mitglieder wurden"} angelegt.
      </Alert>
      <SummaryTiles
        items={[
          { label: "Angelegt", value: created, tone: "text-emerald-700" },
          { label: "Fehlerhaft", value: s.rejected ?? 0 },
          { label: "Duplikate übersprungen", value: s.skipped_duplicates ?? 0 },
          { label: "Abgewählt", value: s.skipped_by_choice ?? 0 },
          { label: "Zeilen gesamt", value: s.total },
        ]}
      />
      {notImported > 0 && !job.purged && (
        <div>
          <Button variant="secondary" onClick={onDownload}>
            <Download className="size-4" aria-hidden />
            Fehlerbericht herunterladen
          </Button>
          <p className="mt-1 text-xs text-muted">
            Enthält jede nicht importierte Zeile mit Grund. Du kannst die Zeilen korrigieren und erneut importieren;
            bereits angelegte Mitglieder werden dabei als Duplikate erkannt.
          </p>
        </div>
      )}
      {rows && rows.items.length > 0 && (
        <Card className="overflow-hidden">
          <h2 className="border-b border-line px-4 py-3 font-medium text-ink">Neue Mitglieder</h2>
          <ul className="divide-y divide-line text-sm">
            {rows.items.map((r) => (
              <li key={r.row_no} className="px-4 py-2">
                {r.member_id ? (
                  <Link
                    href={`/o/${orgId}/members/${r.member_id}`}
                    className="font-medium text-ink hover:text-brand-700 hover:underline"
                  >
                    {rowName(r, job.mapping)}
                  </Link>
                ) : (
                  rowName(r, job.mapping)
                )}
              </li>
            ))}
          </ul>
          {rows.total > rows.items.length && (
            <p className="border-t border-line px-4 py-2 text-xs text-muted">
              Die ersten {rows.items.length} von {rows.total} angezeigt.
            </p>
          )}
        </Card>
      )}
      <Link href={`/o/${orgId}/members`}>
        <Button variant="secondary">Zur Mitgliederliste</Button>
      </Link>
    </div>
  );
}

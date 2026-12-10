"use client";

import { useState } from "react";
import { type ImportJob, importFields, mappingProblems } from "@/lib/imports";
import { Alert, Button, Card, SelectField } from "@/components/ui";

export type MappingValue = {
  columns: (string | null)[];
  default_status: "aktiv" | "antrag";
  default_country: string;
};

/** Step 2: assign each CSV column to a member field, or ignore it. */
export function MappingStep({
  job,
  busy,
  onSubmit,
  onCancel,
  cancelLabel = "Import abbrechen",
}: {
  job: ImportJob;
  busy: boolean;
  onSubmit: (value: MappingValue) => void;
  onCancel?: () => void;
  cancelLabel?: string;
}) {
  const [columns, setColumns] = useState<(string | null)[]>(job.mapping ?? job.suggested_mapping);
  const [defaultStatus, setDefaultStatus] = useState(job.options?.default_status ?? "aktiv");
  const [country, setCountry] = useState(job.options?.default_country ?? "DE");
  const [showProblems, setShowProblems] = useState(false);
  const problems = mappingProblems(columns);

  const setColumn = (i: number, value: string) =>
    setColumns((cols) => cols.map((c, j) => (j === i ? value || null : c)));

  function submit(e: React.FormEvent) {
    e.preventDefault();
    setShowProblems(true);
    if (problems.length === 0) {
      onSubmit({ columns, default_status: defaultStatus, default_country: country });
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      <Card className="overflow-hidden">
        <div className="border-b border-line px-4 py-3">
          <h2 className="font-medium text-ink">Spalten zuordnen</h2>
          <p className="text-sm text-muted">
            Wir haben die Spalten anhand der Überschriften vorbelegt. Bitte prüfe die Zuordnung. Spalten ohne Zuordnung
            werden nicht übernommen.
          </p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-line bg-slate-50 text-xs uppercase tracking-wide text-muted">
              <tr>
                <th className="px-4 py-3 font-medium">Spalte in der Datei</th>
                <th className="hidden px-4 py-3 font-medium md:table-cell">Beispielwerte</th>
                <th className="px-4 py-3 font-medium">Übernehmen als</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {job.header.map((h, i) => {
                const samples = job.sample.map((r) => (r[i] ?? "").trim()).filter(Boolean).slice(0, 3);
                const taken = new Set(columns.filter((c, j) => c && j !== i));
                return (
                  <tr key={i}>
                    <td className="px-4 py-3 font-medium text-ink">{h}</td>
                    <td className="hidden max-w-xs truncate px-4 py-3 text-muted md:table-cell">
                      {samples.join(" · ") || "–"}
                    </td>
                    <td className="px-4 py-2">
                      <label className="sr-only" htmlFor={`map-${i}`}>
                        Übernehmen als für Spalte {h}
                      </label>
                      <select
                        id={`map-${i}`}
                        value={columns[i] ?? ""}
                        onChange={(e) => setColumn(i, e.target.value)}
                        className="h-9 w-full min-w-44 rounded-lg border border-line bg-white px-2 text-sm focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100"
                      >
                        <option value="">– nicht übernehmen –</option>
                        {importFields.map((f) => (
                          <option key={f.key} value={f.key} disabled={taken.has(f.key)}>
                            {f.label}
                            {f.key === "first_name" || f.key === "last_name" ? " *" : ""}
                          </option>
                        ))}
                      </select>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      <Card className="p-4">
        <h2 className="mb-3 font-medium text-ink">Standardwerte für leere Felder</h2>
        <div className="grid gap-3 sm:grid-cols-2">
          <SelectField
            label="Status, wenn keiner angegeben ist"
            value={defaultStatus}
            onChange={(e) => setDefaultStatus(e.target.value as "aktiv" | "antrag")}
          >
            <option value="aktiv">Aktiv</option>
            <option value="antrag">Antrag</option>
          </SelectField>
          <SelectField label="Land, wenn keines angegeben ist" value={country} onChange={(e) => setCountry(e.target.value)}>
            <option value="DE">Deutschland</option>
            <option value="AT">Österreich</option>
            <option value="CH">Schweiz</option>
          </SelectField>
        </div>
        <p className="mt-3 text-xs text-muted">
          Zeilen mit Austrittsdatum werden als beendet übernommen. Fehlende Mitgliedsnummern werden automatisch vergeben.
        </p>
      </Card>

      {showProblems && problems.length > 0 && (
        <Alert>
          {problems.map((p) => (
            <span key={p} className="block">
              {p}
            </span>
          ))}
        </Alert>
      )}

      <div className="flex flex-wrap justify-between gap-2">
        {onCancel ? (
          <Button type="button" variant="ghost" onClick={onCancel} disabled={busy}>
            {cancelLabel}
          </Button>
        ) : (
          <span />
        )}
        <Button type="submit" loading={busy}>
          Zeilen prüfen
        </Button>
      </div>
    </form>
  );
}

"use client";

import clsx from "clsx";
import { useCallback, useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Download } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { errorMessage } from "@/lib/messages";
import {
  canToggle,
  type ImportJob,
  type ImportRowPage,
  problemText,
  type RowFilter,
  rowName,
  rowState,
  rowStateLabels,
  rowStateTone,
} from "@/lib/imports";
import { pageCount } from "@/lib/members";
import { Alert, Badge, Button, Card, Spinner } from "@/components/ui";

const PAGE_SIZE = 50;

export const filterLabels: Record<RowFilter, string> = {
  all: "Alle",
  create: "Werden importiert",
  invalid: "Fehler",
  duplicates: "Duplikate",
  warnings: "Hinweise",
  skip: "Werden nicht importiert",
};

export function SummaryTiles({ items }: { items: { label: string; value: number; tone?: string }[] }) {
  return (
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-5">
      {items.map((i) => (
        <div key={i.label} className="rounded-xl border border-line bg-white p-3">
          <dt className="text-xs text-muted">{i.label}</dt>
          <dd className={clsx("mt-1 text-2xl font-semibold tabular-nums", i.tone ?? "text-ink")}>{i.value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Step 3: summary, every row with its problems, and the choice which rows to import. */
export function PreviewStep({
  job,
  orgId,
  busy,
  onJob,
  onEditMapping,
  onCommit,
  onCancel,
  onDownload,
}: {
  job: ImportJob;
  orgId: string;
  busy: boolean;
  onJob: (job: ImportJob) => void;
  onEditMapping: () => void;
  onCommit: () => void;
  onCancel: () => void;
  onDownload: () => void;
}) {
  const [filter, setFilter] = useState<RowFilter>("all");
  const [page, setPage] = useState(1);
  const [rows, setRows] = useState<ImportRowPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [toggling, setToggling] = useState<number | null>(null);
  // Optimistic choice per row until the reloaded rows confirm it.
  const [pending, setPending] = useState<Record<number, boolean>>({});
  const [confirming, setConfirming] = useState(false);
  const s = job.summary!;

  const load = useCallback(async () => {
    try {
      setRows(
        await api<ImportRowPage>(
          `/org/imports/${job.id}/rows?only=${filter}&page=${page}&page_size=${PAGE_SIZE}`,
          { orgId },
        ),
      );
      setPending({});
    } catch (e) {
      setError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined));
    }
  }, [job.id, orgId, filter, page]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- fetching data from the API is intended
    void load();
  }, [load, job.summary]);

  async function toggle(rowNo: number, include: boolean) {
    if (toggling !== null) return;
    setToggling(rowNo);
    setPending((p) => ({ ...p, [rowNo]: include }));
    setError(null);
    try {
      onJob(
        await api<ImportJob>(`/org/imports/${job.id}/rows/action`, {
          method: "POST",
          orgId,
          body: { row_nos: [rowNo], action: include ? "create" : "skip" },
        }),
      );
    } catch (e) {
      setPending((p) => {
        const rest = { ...p };
        delete rest[rowNo];
        return rest;
      });
      setError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined));
    } finally {
      setToggling(null);
    }
  }

  const pages = rows ? pageCount(rows.total, PAGE_SIZE) : 1;
  const notImported = s.total - s.to_create;

  return (
    <div className="space-y-4">
      <SummaryTiles
        items={[
          { label: "Zeilen", value: s.total },
          { label: "Werden importiert", value: s.to_create, tone: "text-emerald-700" },
          { label: "Fehler", value: s.invalid, tone: s.invalid ? "text-amber-700" : undefined },
          { label: "Duplikate", value: s.duplicates, tone: s.duplicates ? "text-brand-700" : undefined },
          { label: "Mit Hinweis", value: s.with_warnings },
        ]}
      />

      {error && <Alert>{error}</Alert>}

      <Card className="overflow-hidden">
        <div className="flex flex-wrap gap-1 border-b border-line p-2" role="tablist" aria-label="Zeilen filtern">
          {(Object.keys(filterLabels) as RowFilter[]).map((f) => (
            <button
              key={f}
              role="tab"
              aria-selected={filter === f}
              onClick={() => {
                setFilter(f);
                setPage(1);
              }}
              className={clsx(
                "rounded-lg px-3 py-1.5 text-sm",
                filter === f ? "bg-brand-50 font-medium text-brand-700" : "text-muted hover:bg-slate-100 hover:text-ink",
              )}
            >
              {filterLabels[f]}
            </button>
          ))}
        </div>
        {!rows ? (
          <Spinner />
        ) : rows.items.length === 0 ? (
          <p className="px-4 py-8 text-center text-sm text-muted">Keine Zeilen in dieser Ansicht.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-line bg-slate-50 text-xs uppercase tracking-wide text-muted">
                <tr>
                  <th className="px-4 py-3 font-medium">Zeile</th>
                  <th className="px-4 py-3 font-medium">Name</th>
                  <th className="px-4 py-3 font-medium">Ergebnis</th>
                  <th className="px-4 py-3 font-medium">Hinweise</th>
                  <th className="px-4 py-3 font-medium">Importieren</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {rows.items.map((r) => {
                  const state = rowState(r);
                  const name = rowName(r, job.mapping);
                  return (
                    <tr key={r.row_no} className="align-top">
                      <td className="px-4 py-3 tabular-nums text-muted">{r.row_no}</td>
                      <td className="px-4 py-3 font-medium text-ink">{name}</td>
                      <td className="whitespace-nowrap px-4 py-3">
                        <Badge tone={rowStateTone[state]}>{rowStateLabels[state]}</Badge>
                      </td>
                      <td className="px-4 py-3">
                        <ul className="space-y-0.5">
                          {r.errors.map((p, i) => (
                            <li key={`e${i}`} className="text-red-700">
                              {problemText(p, job.header)}
                            </li>
                          ))}
                          {r.duplicate && <li className="text-brand-700">{r.duplicate.message}</li>}
                          {r.warnings.map((p, i) => (
                            <li key={`w${i}`} className="text-muted">
                              {problemText(p, job.header)}
                            </li>
                          ))}
                        </ul>
                      </td>
                      <td className="px-4 py-3">
                        <input
                          type="checkbox"
                          className="size-4 rounded border-line disabled:opacity-40"
                          aria-label={`Zeile ${r.row_no} (${name}) importieren`}
                          checked={pending[r.row_no] ?? r.action === "create"}
                          disabled={!canToggle(r) || busy}
                          onChange={(e) => toggle(r.row_no, e.target.checked)}
                        />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {pages > 1 && (
          <nav aria-label="Seiten" className="flex items-center justify-between border-t border-line px-4 py-3 text-sm">
            <span className="text-muted">
              Seite {page} von {pages}
            </span>
            <div className="flex gap-2">
              <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                <ChevronLeft className="size-4" aria-hidden />
                Zurück
              </Button>
              <Button size="sm" variant="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>
                Weiter
                <ChevronRight className="size-4" aria-hidden />
              </Button>
            </div>
          </nav>
        )}
      </Card>

      <p className="text-sm text-muted">
        Duplikate werden standardmäßig nicht importiert. Bei gleicher E-Mail-Adresse oder gleichem Namen mit
        Geburtsdatum kannst du eine Zeile trotzdem auswählen, zum Beispiel für Familienmitglieder. Eine bereits
        vergebene Mitgliedsnummer kann nicht doppelt importiert werden.
      </p>

      {confirming ? (
        <Card className="border-brand-100 bg-brand-50 p-4">
          <p className="font-medium text-ink">
            {s.to_create} {s.to_create === 1 ? "Mitglied" : "Mitglieder"} jetzt anlegen?
          </p>
          <p className="mt-1 text-sm text-muted">
            {notImported > 0 && `${notImported} ${notImported === 1 ? "Zeile wird" : "Zeilen werden"} nicht importiert. `}
            Alle Prüfungen laufen beim Import noch einmal. Entweder werden alle gewählten Zeilen angelegt oder keine.
          </p>
          <div className="mt-3 flex gap-2">
            <Button onClick={onCommit} loading={busy}>
              Jetzt importieren
            </Button>
            <Button variant="secondary" onClick={() => setConfirming(false)} disabled={busy}>
              Zurück
            </Button>
          </div>
        </Card>
      ) : (
        <div className="flex flex-wrap justify-between gap-2">
          <div className="flex flex-wrap gap-2">
            <Button variant="ghost" onClick={onCancel} disabled={busy}>
              Import abbrechen
            </Button>
            <Button variant="secondary" onClick={onEditMapping} disabled={busy}>
              Zuordnung ändern
            </Button>
            {notImported > 0 && (
              <Button variant="secondary" onClick={onDownload} disabled={busy}>
                <Download className="size-4" aria-hidden />
                Fehlerbericht
              </Button>
            )}
          </div>
          <Button onClick={() => setConfirming(true)} disabled={busy || s.to_create === 0}>
            {s.to_create} {s.to_create === 1 ? "Mitglied" : "Mitglieder"} importieren
          </Button>
        </div>
      )}
    </div>
  );
}

"use client";

import clsx from "clsx";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, Check } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { errorMessage } from "@/lib/messages";
import { downloadErrorReport, formatBytes, type ImportJob } from "@/lib/imports";
import { useOrg } from "@/lib/org";
import { MappingStep, type MappingValue } from "@/components/imports/MappingStep";
import { PreviewStep } from "@/components/imports/PreviewStep";
import { ResultStep } from "@/components/imports/ResultStep";
import { Alert, Button, PageHeader, Spinner } from "@/components/ui";

const STEPS = ["Datei", "Spalten zuordnen", "Vorschau", "Ergebnis"] as const;

function Steps({ current }: { current: number }) {
  return (
    <ol className="mb-6 flex flex-wrap gap-x-6 gap-y-2 text-sm" aria-label="Schritte">
      {STEPS.map((label, i) => (
        <li
          key={label}
          aria-current={i === current ? "step" : undefined}
          className={clsx("flex items-center gap-2", i === current ? "font-medium text-ink" : "text-muted")}
        >
          <span
            className={clsx(
              "flex size-6 items-center justify-center rounded-full text-xs",
              i < current && "bg-emerald-100 text-emerald-700",
              i === current && "bg-brand-600 text-white",
              i > current && "bg-slate-100",
            )}
          >
            {i < current ? <Check className="size-3.5" aria-hidden /> : i + 1}
          </span>
          {label}
        </li>
      ))}
    </ol>
  );
}

export default function ImportWizardPage() {
  const { orgId } = useOrg();
  const { importId } = useParams<{ importId: string }>();
  const [job, setJob] = useState<ImportJob | null>(null);
  const [editMapping, setEditMapping] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const fail = (e: unknown) =>
    setError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined));

  const load = useCallback(async () => {
    try {
      setJob(await api<ImportJob>(`/org/imports/${importId}`, { orgId }));
    } catch (e) {
      fail(e);
    }
  }, [importId, orgId]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- fetching data from the API on mount is intended
    void load();
  }, [load]);

  async function run(action: () => Promise<ImportJob>) {
    setBusy(true);
    setError(null);
    try {
      setJob(await action());
      return true;
    } catch (e) {
      fail(e);
      return false;
    } finally {
      setBusy(false);
    }
  }

  const map = async (value: MappingValue) => {
    if (await run(() => api<ImportJob>(`/org/imports/${importId}/mapping`, { method: "PUT", orgId, body: value }))) {
      setEditMapping(false);
    }
  };
  const commit = () => run(() => api<ImportJob>(`/org/imports/${importId}/commit`, { method: "POST", orgId }));
  const cancel = () => run(() => api<ImportJob>(`/org/imports/${importId}/cancel`, { method: "POST", orgId }));
  const download = async () => {
    if (!job) return;
    setError(null);
    try {
      await downloadErrorReport(orgId, job);
    } catch (e) {
      fail(e);
    }
  };

  const step = !job
    ? 0
    : job.status === "committed"
      ? 3
      : job.status === "validated" && !editMapping
        ? 2
        : 1;

  return (
    <div className="max-w-5xl">
      <Link
        href={`/o/${orgId}/members/import`}
        className="mb-4 inline-flex items-center gap-1 text-sm text-muted hover:text-ink"
      >
        <ArrowLeft className="size-4" aria-hidden /> Alle Importe
      </Link>
      <PageHeader
        title="Mitglieder importieren"
        description={job ? `${job.file_name} · ${job.row_count} Zeilen · ${formatBytes(job.file_size)}` : undefined}
      />
      {error && (
        <div className="mb-4">
          <Alert>{error}</Alert>
        </div>
      )}
      {!job ? (
        !error && <Spinner />
      ) : job.status === "cancelled" ? (
        <div className="space-y-4">
          <Alert tone="info">Dieser Import wurde abgebrochen. Die Inhalte der Datei wurden gelöscht.</Alert>
          <Link href={`/o/${orgId}/members/import`}>
            <Button variant="secondary">Neue Datei hochladen</Button>
          </Link>
        </div>
      ) : (
        <>
          <Steps current={step} />
          {step === 1 && (
            <MappingStep
              job={job}
              busy={busy}
              onSubmit={map}
              onCancel={job.status === "uploaded" ? cancel : () => setEditMapping(false)}
              cancelLabel={job.status === "uploaded" ? "Import abbrechen" : "Zurück zur Vorschau"}
            />
          )}
          {step === 2 && (
            <PreviewStep
              job={job}
              orgId={orgId}
              busy={busy}
              onJob={setJob}
              onEditMapping={() => setEditMapping(true)}
              onCommit={commit}
              onCancel={cancel}
              onDownload={download}
            />
          )}
          {step === 3 && <ResultStep job={job} orgId={orgId} onDownload={download} />}
        </>
      )}
    </div>
  );
}

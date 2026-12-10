"use client";

import { useState } from "react";
import { legalForms } from "@/lib/messages";
import type { Org } from "@/lib/types";
import { Button, Field, SelectField } from "@/components/ui";

export type OrgFormValues = {
  name: string;
  legal_form: string;
  is_nonprofit: boolean;
  creditor_id?: string | null;
  fiscal_year_start_month?: number;
};

const months = [
  "Januar", "Februar", "März", "April", "Mai", "Juni",
  "Juli", "August", "September", "Oktober", "November", "Dezember",
];

export function OrgForm({
  initial,
  extended,
  submitLabel,
  busy,
  disabled,
  onSubmit,
}: {
  initial?: Partial<Org>;
  extended?: boolean;
  submitLabel: string;
  busy?: boolean;
  disabled?: boolean;
  onSubmit: (values: OrgFormValues) => void;
}) {
  const [name, setName] = useState(initial?.name ?? "");
  const [legalForm, setLegalForm] = useState(initial?.legal_form ?? "ev");
  const [nonprofit, setNonprofit] = useState(initial?.is_nonprofit ?? true);
  const [creditorId, setCreditorId] = useState(initial?.creditor_id ?? "");
  const [fyStart, setFyStart] = useState(initial?.fiscal_year_start_month ?? 1);

  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit({
          name: name.trim(),
          legal_form: legalForm,
          is_nonprofit: nonprofit,
          ...(extended
            ? { creditor_id: creditorId.trim() || null, fiscal_year_start_month: fyStart }
            : {}),
        });
      }}
    >
      <fieldset disabled={disabled} className="space-y-4">
        <Field label="Name der Organisation" required value={name} onChange={(e) => setName(e.target.value)} />
        <SelectField label="Rechtsform" value={legalForm} onChange={(e) => setLegalForm(e.target.value)}>
          {Object.entries(legalForms).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </SelectField>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            className="size-4 rounded border-line"
            checked={nonprofit}
            onChange={(e) => setNonprofit(e.target.checked)}
          />
          Gemeinnützig
        </label>
        {extended && (
          <>
            <Field
              label="Gläubiger-Identifikationsnummer (SEPA)"
              hint="Wird für Lastschriften benötigt, z. B. DE98ZZZ09999999999"
              value={creditorId}
              maxLength={35}
              onChange={(e) => setCreditorId(e.target.value)}
            />
            <SelectField
              label="Beginn des Geschäftsjahres"
              value={fyStart}
              onChange={(e) => setFyStart(Number(e.target.value))}
            >
              {months.map((m, i) => (
                <option key={m} value={i + 1}>
                  {m}
                </option>
              ))}
            </SelectField>
          </>
        )}
        <Button type="submit" loading={busy} disabled={!name.trim()}>
          {submitLabel}
        </Button>
      </fieldset>
    </form>
  );
}

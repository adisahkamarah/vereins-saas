"use client";

import { useState } from "react";
import type { Category, MemberField, MemberFormValues } from "@/lib/members";
import type { Department } from "@/lib/types";
import { DepartmentPicker } from "@/components/DepartmentPicker";
import { Button, Field, SelectField } from "@/components/ui";

export function MemberForm({
  initial,
  categories,
  departments = [],
  submitLabel,
  busy,
  disabled,
  showNumberHint,
  onSubmit,
  onCancel,
}: {
  initial: MemberFormValues;
  categories: Category[];
  /** Departments that may be chosen (for scoped users: only their own). */
  departments?: Department[];
  submitLabel: string;
  busy?: boolean;
  disabled?: boolean;
  showNumberHint?: boolean;
  onSubmit: (values: MemberFormValues) => void;
  onCancel?: () => void;
}) {
  const [v, setV] = useState<MemberFormValues>(initial);
  const bind = (f: MemberField) => ({
    value: v[f],
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
      setV((prev) => ({ ...prev, [f]: e.target.value })),
  });
  const valid = v.first_name.trim() !== "" && v.last_name.trim() !== "";

  return (
    <form
      className="space-y-6"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit(v);
      }}
    >
      <fieldset disabled={disabled} className="space-y-6">
        <section className="space-y-4">
          <h2 className="text-sm font-semibold text-ink">Person</h2>
          <div className="grid gap-4 sm:grid-cols-6">
            <Field label="Anrede" className="sm:col-span-2" maxLength={30} {...bind("salutation")} />
            <Field label="Vorname" required className="sm:col-span-2" maxLength={100} {...bind("first_name")} />
            <Field label="Nachname" required className="sm:col-span-2" maxLength={100} {...bind("last_name")} />
            <Field label="Geburtsdatum" type="date" className="sm:col-span-2" {...bind("birth_date")} />
            <Field label="E-Mail" type="email" className="sm:col-span-2" {...bind("email")} />
            <Field label="Telefon" type="tel" className="sm:col-span-2" maxLength={40} {...bind("phone")} />
            <Field label="Straße und Hausnummer" className="sm:col-span-6" maxLength={200} {...bind("street")} />
            <Field label="PLZ" className="sm:col-span-2" maxLength={20} {...bind("postal_code")} />
            <Field label="Ort" className="sm:col-span-3" maxLength={100} {...bind("city")} />
            <Field
              label="Land"
              className="sm:col-span-1"
              maxLength={2}
              hint="z. B. DE"
              {...bind("country")}
              onChange={(e) => setV((prev) => ({ ...prev, country: e.target.value.toUpperCase() }))}
            />
          </div>
        </section>
        <section className="space-y-4">
          <h2 className="text-sm font-semibold text-ink">Mitgliedschaft</h2>
          <div className="grid gap-4 sm:grid-cols-6">
            <Field
              label="Mitgliedsnummer"
              className="sm:col-span-2"
              maxLength={30}
              hint={showNumberHint ? "Leer lassen für die nächste freie Nummer" : undefined}
              {...bind("member_number")}
            />
            <SelectField label="Kategorie" className="sm:col-span-2" {...bind("category_id")}>
              <option value="">Keine Kategorie</option>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </SelectField>
            <Field label="Eintrittsdatum" type="date" className="sm:col-span-2" {...bind("entry_date")} />
          </div>
          {departments.length > 0 && (
            <DepartmentPicker
              legend="Abteilungen"
              departments={departments}
              value={v.department_ids}
              onChange={(ids) => setV((prev) => ({ ...prev, department_ids: ids }))}
            />
          )}
          <div className="space-y-1.5">
            <label htmlFor="member-notes" className="block text-sm font-medium text-ink">
              Notizen
            </label>
            <textarea
              id="member-notes"
              rows={3}
              maxLength={5000}
              className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100"
              {...bind("notes")}
            />
          </div>
        </section>
        <div className="flex gap-2">
          <Button type="submit" loading={busy} disabled={!valid}>
            {submitLabel}
          </Button>
          {onCancel && (
            <Button type="button" variant="secondary" onClick={onCancel}>
              Abbrechen
            </Button>
          )}
        </div>
      </fieldset>
    </form>
  );
}

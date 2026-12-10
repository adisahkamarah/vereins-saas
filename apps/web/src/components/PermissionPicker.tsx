"use client";

import { permissionLabels } from "@/lib/messages";

export const permissionGroups: { label: string; keys: string[] }[] = [
  { label: "Organisation", keys: ["org.manage", "users.manage", "roles.read", "roles.manage", "audit.read"] },
  { label: "Abteilungen", keys: ["departments.read", "departments.manage"] },
  { label: "Mitglieder", keys: ["members.read", "members.manage", "members.import"] },
  { label: "Finanzen und Vergütung", keys: ["finance.read", "finance.manage", "compensation.read", "compensation.manage"] },
  { label: "Dokumente", keys: ["documents.read", "documents.manage"] },
];

/** Permissions the current user does not hold are disabled: the backend refuses them too. */
export function PermissionPicker({
  value,
  onChange,
  grantable,
  disabled,
}: {
  value: string[];
  onChange?: (next: string[]) => void;
  grantable: string[];
  disabled?: boolean;
}) {
  const toggle = (key: string) =>
    onChange?.(value.includes(key) ? value.filter((k) => k !== key) : [...value, key]);
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {permissionGroups.map((g) => (
        <fieldset key={g.label}>
          <legend className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">{g.label}</legend>
          <div className="space-y-1.5">
            {g.keys.map((key) => {
              const locked = disabled || !grantable.includes(key);
              return (
                <label key={key} className={`flex items-center gap-2 text-sm ${locked ? "text-slate-400" : ""}`}>
                  <input
                    type="checkbox"
                    className="size-4 rounded border-line"
                    checked={value.includes(key)}
                    disabled={locked}
                    onChange={() => toggle(key)}
                  />
                  {permissionLabels[key] ?? key}
                </label>
              );
            })}
          </div>
        </fieldset>
      ))}
    </div>
  );
}

"use client";

import { moduleLabels } from "@/lib/messages";

/** New module list with `key` switched on or off. Other modules are kept unchanged. */
export function toggleModule(current: string[], key: string, on: boolean): string[] {
  const rest = current.filter((m) => m !== key);
  return (on ? [...rest, key] : rest).sort();
}

export function ModuleSettings({
  enabled,
  disabled,
  onChange,
}: {
  enabled: string[];
  disabled?: boolean;
  onChange: (next: string[]) => void;
}) {
  return (
    <fieldset disabled={disabled} className="space-y-4">
      {Object.entries(moduleLabels).map(([key, { label, description }]) => (
        <label key={key} className="flex items-start gap-3">
          <input
            type="checkbox"
            className="mt-0.5 size-4 rounded border-line"
            checked={enabled.includes(key)}
            onChange={(e) => onChange(toggleModule(enabled, key, e.target.checked))}
          />
          <span>
            <span className="block text-sm font-medium">{label}</span>
            <span className="block text-sm text-muted">{description}</span>
          </span>
        </label>
      ))}
    </fieldset>
  );
}

"use client";

import type { Department } from "@/lib/types";

/** Departments sorted as a tree: each parent followed by its children, with their depth. */
export function departmentTree(departments: Department[]): { dep: Department; depth: number }[] {
  const ids = new Set(departments.map((d) => d.id));
  const children = new Map<string | null, Department[]>();
  for (const d of departments) {
    const parent = d.parent_id && ids.has(d.parent_id) ? d.parent_id : null;
    children.set(parent, [...(children.get(parent) ?? []), d]);
  }
  const out: { dep: Department; depth: number }[] = [];
  const walk = (parent: string | null, depth: number) => {
    for (const d of (children.get(parent) ?? []).sort((a, b) => a.name.localeCompare(b.name, "de"))) {
      out.push({ dep: d, depth });
      walk(d.id, depth + 1);
    }
  };
  walk(null, 0);
  return out;
}

export function DepartmentPicker({
  legend,
  departments,
  value,
  onChange,
  disabled,
}: {
  legend: string;
  departments: Department[];
  value: string[];
  onChange: (ids: string[]) => void;
  disabled?: boolean;
}) {
  const toggle = (id: string) => onChange(value.includes(id) ? value.filter((v) => v !== id) : [...value, id]);
  return (
    <fieldset disabled={disabled} className="space-y-2">
      <legend className="text-sm font-medium text-ink">{legend}</legend>
      <div className="grid gap-1.5 sm:grid-cols-2">
        {departmentTree(departments).map(({ dep, depth }) => (
          <label key={dep.id} className="flex items-center gap-2 text-sm" style={{ paddingLeft: depth * 16 }}>
            <input
              type="checkbox"
              className="size-4 rounded border-line"
              checked={value.includes(dep.id)}
              onChange={() => toggle(dep.id)}
            />
            {dep.name}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

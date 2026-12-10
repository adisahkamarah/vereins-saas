"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Department, OrgSession } from "@/lib/types";

/** Departments of the organisation; null while loading, empty without departments.read. */
export function useDepartments(orgId: string, includeArchived = false): Department[] | null {
  const [deps, setDeps] = useState<Department[] | null>(null);
  useEffect(() => {
    api<Department[]>(`/org/departments${includeArchived ? "?include_archived=true" : ""}`, { orgId })
      .then(setDeps)
      .catch(() => setDeps([]));
  }, [orgId, includeArchived]);
  return deps;
}

/** Departments a user may put members into: all, or only those in their scope. */
export function pickableDepartments(all: Department[] | null, session: OrgSession | null): Department[] {
  if (!all) return [];
  const scope = session?.scope_department_ids;
  const active = all.filter((d) => !d.archived_at);
  return scope ? active.filter((d) => scope.includes(d.id)) : active;
}

"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Plus, Search, Tags, Upload } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { errorMessage } from "@/lib/messages";
import {
  type Category,
  formatDate,
  type ListParams,
  memberQuery,
  type MemberPage,
  type MemberStatus,
  pageCount,
  statusLabels,
  statusTone,
} from "@/lib/members";
import { useOrg } from "@/lib/org";
import { pickableDepartments, useDepartments } from "@/lib/departments";
import { departmentTree } from "@/components/DepartmentPicker";
import { Alert, Badge, Button, Card, EmptyState, PageHeader, SelectField, Spinner } from "@/components/ui";

const PAGE_SIZE = 25;

export default function MembersPage() {
  const { orgId, can, session } = useOrg();
  const manage = can("members.manage");
  const canImport = can("members.import") && session?.member_scope === "all";
  const departments = pickableDepartments(useDepartments(orgId), session);
  const [search, setSearch] = useState("");
  const [params, setParams] = useState<ListParams>({ page: 1, page_size: PAGE_SIZE });
  const [data, setData] = useState<MemberPage | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Category[]>("/org/membership-categories", { orgId }).then(setCategories).catch(() => {});
  }, [orgId]);

  useEffect(() => {
    const ctrl = new AbortController();
    api<MemberPage>(`/org/members${memberQuery(params)}`, { orgId, signal: ctrl.signal })
      .then((d) => {
        setData(d);
        setError(null);
      })
      .catch((e) => {
        if (ctrl.signal.aborted) return;
        setError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined));
      });
    return () => ctrl.abort();
  }, [orgId, params]);

  // Search as you type, after a short pause.
  useEffect(() => {
    const t = setTimeout(() => setParams((p) => (p.q === search ? p : { ...p, q: search, page: 1 })), 300);
    return () => clearTimeout(t);
  }, [search]);

  const update = (patch: Partial<ListParams>) => setParams((p) => ({ ...p, ...patch, page: 1 }));
  const pages = data ? pageCount(data.total, PAGE_SIZE) : 1;
  const page = params.page ?? 1;

  return (
    <>
      <PageHeader
        title="Mitglieder"
        description={data ? `${data.total} ${data.total === 1 ? "Mitglied" : "Mitglieder"}` : undefined}
        actions={
          <>
            <Link href={`/o/${orgId}/members/categories`}>
              <Button variant="secondary">
                <Tags className="size-4" aria-hidden />
                Kategorien
              </Button>
            </Link>
            {canImport && (
              <Link href={`/o/${orgId}/members/import`}>
                <Button variant="secondary">
                  <Upload className="size-4" aria-hidden />
                  Importieren
                </Button>
              </Link>
            )}
            {manage && (
              <Link href={`/o/${orgId}/members/new`}>
                <Button>
                  <Plus className="size-4" aria-hidden />
                  Mitglied anlegen
                </Button>
              </Link>
            )}
          </>
        }
      />

      <Card className="mb-4 p-4">
        <div className="grid gap-3 sm:grid-cols-5 sm:items-end">
          <div className="space-y-1.5 sm:col-span-2">
            <label htmlFor="member-search" className="block text-sm font-medium text-ink">
              Suche
            </label>
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden />
              <input
                id="member-search"
                type="search"
                placeholder="Name, E-Mail, Ort oder Mitgliedsnummer"
                value={search}
                maxLength={100}
                onChange={(e) => setSearch(e.target.value)}
                className="h-10 w-full rounded-lg border border-line bg-white pl-9 pr-3 text-sm focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100"
              />
            </div>
          </div>
          <SelectField
            label="Status"
            value={params.status?.[0] ?? ""}
            onChange={(e) => update({ status: e.target.value ? [e.target.value as MemberStatus] : undefined })}
          >
            <option value="">Alle</option>
            {Object.entries(statusLabels).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </SelectField>
          <SelectField
            label="Kategorie"
            value={params.category_id ?? ""}
            onChange={(e) => update({ category_id: e.target.value || undefined })}
          >
            <option value="">Alle</option>
            {categories.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </SelectField>
          <SelectField
            label="Abteilung"
            value={params.department_id ?? ""}
            onChange={(e) => update({ department_id: e.target.value || undefined })}
          >
            <option value="">Alle</option>
            {departmentTree(departments).map(({ dep, depth }) => (
              <option key={dep.id} value={dep.id}>
                {"\u00a0\u00a0".repeat(depth)}
                {dep.name}
              </option>
            ))}
          </SelectField>
        </div>
        <label className="mt-3 flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            className="size-4 rounded border-line"
            checked={!!params.include_archived}
            onChange={(e) => update({ include_archived: e.target.checked })}
          />
          Archivierte anzeigen
        </label>
      </Card>

      {error && (
        <div className="mb-4">
          <Alert>{error}</Alert>
        </div>
      )}

      {!data ? (
        !error && <Spinner />
      ) : data.items.length === 0 ? (
        <EmptyState
          title={params.q || params.status || params.category_id || params.department_id ? "Keine Treffer" : "Noch keine Mitglieder"}
        >
          {manage && !params.q && "Lege das erste Mitglied an."}
        </EmptyState>
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-line bg-slate-50 text-xs uppercase tracking-wide text-muted">
                <tr>
                  <th className="px-4 py-3 font-medium">Nr.</th>
                  <th className="px-4 py-3 font-medium">Name</th>
                  <th className="hidden px-4 py-3 font-medium md:table-cell">Ort</th>
                  <th className="hidden px-4 py-3 font-medium md:table-cell">Kategorie</th>
                  <th className="hidden px-4 py-3 font-medium lg:table-cell">Abteilungen</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                  <th className="hidden px-4 py-3 font-medium sm:table-cell">Eintritt</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data.items.map((m) => (
                  <tr key={m.id} className="hover:bg-slate-50">
                    <td className="px-4 py-3 tabular-nums text-muted">{m.member_number}</td>
                    <td className="px-4 py-3">
                      <Link href={`/o/${orgId}/members/${m.id}`} className="font-medium text-ink hover:text-brand-700 hover:underline">
                        {m.last_name}, {m.first_name}
                      </Link>
                      {m.email && <span className="block text-xs text-muted">{m.email}</span>}
                    </td>
                    <td className="hidden px-4 py-3 md:table-cell">{m.city}</td>
                    <td className="hidden px-4 py-3 md:table-cell">{m.category_name}</td>
                    <td className="hidden px-4 py-3 lg:table-cell">{m.department_names.join(", ")}</td>
                    <td className="px-4 py-3">
                      <Badge tone={statusTone[m.status]}>{statusLabels[m.status]}</Badge>
                      {m.archived && <span className="ml-2 text-xs text-muted">archiviert</span>}
                    </td>
                    <td className="hidden px-4 py-3 sm:table-cell">{formatDate(m.entry_date)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {pages > 1 && (
            <nav aria-label="Seiten" className="flex items-center justify-between border-t border-line px-4 py-3 text-sm">
              <span className="text-muted">
                Seite {page} von {pages}
              </span>
              <div className="flex gap-2">
                <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setParams((p) => ({ ...p, page: page - 1 }))}>
                  <ChevronLeft className="size-4" aria-hidden />
                  Zurück
                </Button>
                <Button size="sm" variant="secondary" disabled={page >= pages} onClick={() => setParams((p) => ({ ...p, page: page + 1 }))}>
                  Weiter
                  <ChevronRight className="size-4" aria-hidden />
                </Button>
              </div>
            </nav>
          )}
        </Card>
      )}
    </>
  );
}

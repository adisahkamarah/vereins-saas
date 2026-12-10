"use client";

import clsx from "clsx";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { ChevronsUpDown, Contact, LayoutDashboard, Menu, Network, Settings, Shield, Users, X } from "lucide-react";
import { api } from "@/lib/api";
import { useOrg } from "@/lib/org";
import type { MyOrg } from "@/lib/types";
import { Logo, UserMenu } from "@/components/TopBar";

export type NavItem = {
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  permission?: string;
  /** Shown only while this module is switched on for the organisation. */
  module?: string;
};

export function navItems(orgId: string): NavItem[] {
  return [
    { href: `/o/${orgId}`, label: "Übersicht", icon: LayoutDashboard },
    { href: `/o/${orgId}/members`, label: "Mitglieder", icon: Contact, permission: "members.read", module: "members" },
    { href: `/o/${orgId}/departments`, label: "Abteilungen", icon: Network, permission: "departments.read" },
    { href: `/o/${orgId}/users`, label: "Benutzer", icon: Users, permission: "roles.read" },
    { href: `/o/${orgId}/roles`, label: "Rollen & Rechte", icon: Shield, permission: "roles.read" },
    { href: `/o/${orgId}/settings`, label: "Einstellungen", icon: Settings, permission: "org.manage" },
  ];
}

/** Navigation only shows what the user may open; the backend enforces it regardless. */
export function filterNav(items: NavItem[], can: (p: string) => boolean, modules: string[]): NavItem[] {
  return items.filter(
    (i) => (!i.permission || can(i.permission)) && (!i.module || modules.includes(i.module)),
  );
}

export function visibleNav(orgId: string, can: (p: string) => boolean, modules: string[] = []): NavItem[] {
  return filterNav(navItems(orgId), can, modules);
}

function OrgSwitcher() {
  const { session, orgId } = useOrg();
  const [orgs, setOrgs] = useState<MyOrg[]>([]);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (open && orgs.length === 0) api<MyOrg[]>("/orgs").then(setOrgs).catch(() => {});
  }, [open, orgs.length]);

  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full items-center justify-between rounded-lg border border-line bg-white px-3 py-2 text-left hover:bg-slate-50"
      >
        <span className="min-w-0">
          <span className="block truncate text-sm font-medium">{session?.org.name ?? "…"}</span>
          <span className="block text-xs text-muted">{session?.role_name}</span>
        </span>
        <ChevronsUpDown className="size-4 shrink-0 text-muted" aria-hidden />
      </button>
      {open && (
        <ul className="absolute z-20 mt-1 w-full rounded-lg border border-line bg-white py-1 shadow-lg">
          {orgs.map(({ org }) => (
            <li key={org.id}>
              <Link
                href={`/o/${org.id}`}
                onClick={() => setOpen(false)}
                className={clsx(
                  "block truncate px-3 py-2 text-sm hover:bg-slate-50",
                  org.id === orgId && "font-medium text-brand-700",
                )}
              >
                {org.name}
              </Link>
            </li>
          ))}
          <li className="border-t border-line">
            <Link href="/orgs" className="block px-3 py-2 text-sm text-muted hover:bg-slate-50">
              Alle Organisationen
            </Link>
          </li>
        </ul>
      )}
    </div>
  );
}

function Nav({ onNavigate }: { onNavigate?: () => void }) {
  const { orgId, can, session } = useOrg();
  const pathname = usePathname();
  return (
    <nav aria-label="Hauptnavigation" className="space-y-1">
      {visibleNav(orgId, can, session?.org.enabled_modules ?? []).map(({ href, label, icon: Icon }) => {
        const active = pathname === href || (href !== `/o/${orgId}` && pathname.startsWith(`${href}/`));
        return (
          <Link
            key={href}
            href={href}
            onClick={onNavigate}
            aria-current={active ? "page" : undefined}
            className={clsx(
              "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium",
              active ? "bg-brand-50 text-brand-700" : "text-slate-600 hover:bg-slate-100 hover:text-ink",
            )}
          >
            <Icon className="size-4" aria-hidden />
            {label}
          </Link>
        );
      })}
    </nav>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  return (
    <div className="min-h-screen lg:flex">
      <aside className="hidden w-64 shrink-0 flex-col gap-6 border-r border-line bg-white p-4 lg:flex">
        <Logo />
        <OrgSwitcher />
        <Nav />
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-30 lg:hidden" role="dialog" aria-modal="true" aria-label="Menü">
          <div className="absolute inset-0 bg-slate-900/30" onClick={() => setMobileOpen(false)} />
          <div className="absolute inset-y-0 left-0 flex w-72 flex-col gap-6 bg-white p-4 shadow-xl">
            <div className="flex items-center justify-between">
              <Logo />
              <button type="button" onClick={() => setMobileOpen(false)} aria-label="Menü schließen">
                <X className="size-5" aria-hidden />
              </button>
            </div>
            <OrgSwitcher />
            <Nav onNavigate={() => setMobileOpen(false)} />
          </div>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-16 items-center justify-between border-b border-line bg-white px-4 lg:px-8">
          <button
            type="button"
            className="lg:hidden"
            onClick={() => setMobileOpen(true)}
            aria-label="Menü öffnen"
          >
            <Menu className="size-5" aria-hidden />
          </button>
          <div className="flex-1" />
          <UserMenu />
        </header>
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-8 lg:px-8">{children}</main>
      </div>
    </div>
  );
}

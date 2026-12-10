"use client";

import Link from "next/link";
import { Building2, LogOut } from "lucide-react";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui";

export function UserMenu() {
  const { user, logout } = useSession();
  if (!user) return null;
  return (
    <div className="flex items-center gap-3">
      <Link href="/account" className="hidden rounded-lg px-2 py-1 text-right hover:bg-slate-50 sm:block">
        <p className="text-sm font-medium leading-tight text-ink">{user.name}</p>
        <p className="text-xs leading-tight text-muted">{user.email}</p>
      </Link>
      <Button variant="ghost" size="sm" onClick={() => void logout()} aria-label="Abmelden">
        <LogOut className="size-4" aria-hidden />
        <span className="hidden sm:inline">Abmelden</span>
      </Button>
    </div>
  );
}

export function Logo() {
  return (
    <Link href="/orgs" className="flex items-center gap-2 text-ink">
      <span className="flex size-8 items-center justify-center rounded-lg bg-brand-600 text-white">
        <Building2 className="size-4" aria-hidden />
      </span>
      <span className="font-semibold tracking-tight">Vereins-SaaS</span>
    </Link>
  );
}

export function SimpleTopBar() {
  return (
    <header className="border-b border-line bg-white">
      <div className="mx-auto flex h-16 max-w-5xl items-center justify-between px-4">
        <Logo />
        <UserMenu />
      </div>
    </header>
  );
}

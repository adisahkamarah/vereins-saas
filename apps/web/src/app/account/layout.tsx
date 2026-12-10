"use client";

import { RequireAuth } from "@/components/RequireAuth";
import { SimpleTopBar } from "@/components/TopBar";

export default function AccountLayout({ children }: { children: React.ReactNode }) {
  return (
    <RequireAuth>
      <SimpleTopBar />
      <main className="mx-auto max-w-2xl px-4 py-8">{children}</main>
    </RequireAuth>
  );
}

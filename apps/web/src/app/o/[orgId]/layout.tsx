"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { RequireAuth } from "@/components/RequireAuth";
import { AppShell } from "@/components/AppShell";
import { OrgProvider, useOrg } from "@/lib/org";
import { errorMessage } from "@/lib/messages";
import { Alert, Spinner } from "@/components/ui";

function OrgGate({ children }: { children: React.ReactNode }) {
  const { session, error } = useOrg();
  if (error) {
    return (
      <div className="mx-auto max-w-md space-y-4 px-4 py-16">
        <Alert>{errorMessage(error.detail, error.status)}</Alert>
        <Link href="/orgs" className="text-sm text-brand-600 hover:underline">
          Zur Organisationsauswahl
        </Link>
      </div>
    );
  }
  if (!session) return <Spinner />;
  return <AppShell>{children}</AppShell>;
}

export default function OrgLayout({ children }: { children: React.ReactNode }) {
  const { orgId } = useParams<{ orgId: string }>();
  return (
    <RequireAuth>
      {/* key: a different organisation never reuses the previous one's state */}
      <OrgProvider key={orgId} orgId={orgId}>
        <OrgGate>{children}</OrgGate>
      </OrgProvider>
    </RequireAuth>
  );
}

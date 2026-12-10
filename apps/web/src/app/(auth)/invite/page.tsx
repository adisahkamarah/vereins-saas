"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { errorMessage } from "@/lib/messages";
import { readFragmentToken } from "@/lib/fragment";
import { useSession } from "@/lib/session";
import { Alert, Button, Spinner } from "@/components/ui";

type Preview = { org_name: string; email: string; role_name: string; expires_at: string };

const STORAGE_KEY = "pending-invitation";

export default function InvitePage() {
  const router = useRouter();
  const { user, loading, logout } = useSession();
  const [token, setToken] = useState<string | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const t = readFragmentToken(STORAGE_KEY);
    // eslint-disable-next-line react-hooks/set-state-in-effect -- fetching data from the API on mount is intended
    setToken(t);
    if (!t) {
      setError(errorMessage("invalid_or_expired_token"));
      return;
    }
    api<Preview>("/invitations/preview", { method: "POST", body: { token: t } })
      .then(setPreview)
      .catch((e) => setError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined)));
  }, []);

  async function accept() {
    if (!token) return;
    setBusy(true);
    setError(null);
    try {
      const { org_id } = await api<{ org_id: string }>("/invitations/accept", { method: "POST", body: { token } });
      sessionStorage.removeItem(STORAGE_KEY);
      router.replace(`/o/${org_id}`);
    } catch (e) {
      setError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined));
      setBusy(false);
    }
  }

  if (error) {
    return (
      <div className="space-y-4">
        <h1 className="text-xl font-semibold">Einladung</h1>
        <Alert>{error}</Alert>
        <Link href="/login" className="text-sm text-brand-600 hover:underline">Zur Anmeldung</Link>
      </div>
    );
  }
  if (!preview || loading) return <Spinner />;

  const wrongAccount = user && user.email !== preview.email;
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Einladung zu {preview.org_name}</h1>
      <p className="text-sm text-muted">
        Du wurdest als <strong className="text-ink">{preview.role_name}</strong> eingeladen. Die Einladung gilt für{" "}
        <strong className="text-ink">{preview.email}</strong>.
      </p>
      {!user && (
        <div className="space-y-2">
          <Link href={`/register?next=/invite`} className="block">
            <Button className="w-full">Konto erstellen und annehmen</Button>
          </Link>
          <Link href={`/login?next=/invite`} className="block">
            <Button variant="secondary" className="w-full">Ich habe schon ein Konto</Button>
          </Link>
        </div>
      )}
      {wrongAccount && (
        <>
          <Alert>Du bist als {user.email} angemeldet. Bitte melde dich mit {preview.email} an.</Alert>
          <Button variant="secondary" className="w-full" onClick={() => void logout()}>Abmelden</Button>
        </>
      )}
      {user && !wrongAccount && (
        <Button className="w-full" loading={busy} onClick={() => void accept()}>Einladung annehmen</Button>
      )}
    </div>
  );
}

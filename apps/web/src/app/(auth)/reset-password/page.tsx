"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { errorMessage } from "@/lib/messages";
import { MIN_PASSWORD } from "@/lib/constants";
import { readFragmentToken } from "@/lib/fragment";
import { Alert, Button, Field } from "@/components/ui";

export default function ResetPasswordPage() {
  const router = useRouter();
  const [token, setToken] = useState<string | null | undefined>(undefined);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // eslint-disable-next-line react-hooks/set-state-in-effect -- fetching data from the API on mount is intended
  useEffect(() => setToken(readFragmentToken()), []);

  if (token === null) {
    return (
      <div className="space-y-4">
        <h1 className="text-xl font-semibold">Neues Passwort</h1>
        <Alert>{errorMessage("invalid_or_expired_token")}</Alert>
        <Link href="/forgot-password" className="text-sm text-brand-600 hover:underline">Neuen Link anfordern</Link>
      </div>
    );
  }

  const valid = password.length >= MIN_PASSWORD && password === confirm;
  return (
    <form
      className="space-y-4"
      onSubmit={async (e) => {
        e.preventDefault();
        if (!valid || !token) return;
        setBusy(true);
        setError(null);
        try {
          await api("/auth/password-reset/confirm", { method: "POST", body: { token, password } });
          router.replace("/login?reset=1");
        } catch (err) {
          setError(err instanceof ApiError ? errorMessage(err.detail, err.status) : errorMessage(undefined));
          setBusy(false);
        }
      }}
    >
      <div>
        <h1 className="text-xl font-semibold">Neues Passwort</h1>
        <p className="mt-1 text-sm text-muted">Danach wirst du auf allen Geräten abgemeldet.</p>
      </div>
      {error && <Alert>{error}</Alert>}
      <Field label="Neues Passwort" type="password" autoComplete="new-password" required
        hint={`Mindestens ${MIN_PASSWORD} Zeichen`}
        error={password && password.length < MIN_PASSWORD ? `Mindestens ${MIN_PASSWORD} Zeichen` : undefined}
        value={password} onChange={(e) => setPassword(e.target.value)} />
      <Field label="Passwort wiederholen" type="password" autoComplete="new-password" required
        error={confirm && confirm !== password ? "Die Passwörter stimmen nicht überein" : undefined}
        value={confirm} onChange={(e) => setConfirm(e.target.value)} />
      <Button type="submit" className="w-full" loading={busy} disabled={!valid}>Passwort speichern</Button>
    </form>
  );
}

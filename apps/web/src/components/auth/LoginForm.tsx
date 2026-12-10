"use client";

import Link from "next/link";
import { useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { errorMessage } from "@/lib/messages";
import { safeNext } from "@/lib/redirect";
import { useSession } from "@/lib/session";
import { Alert, Button, Field } from "@/components/ui";


export function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const { refresh } = useSession();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [totp, setTotp] = useState("");
  const [needsMfa, setNeedsMfa] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/auth/login", {
        method: "POST",
        body: { email, password, totp_code: needsMfa ? totp : undefined },
      });
      await refresh();
      router.replace(safeNext(params.get("next")));
    } catch (err) {
      if (err instanceof ApiError && err.detail === "mfa_required") {
        setNeedsMfa(true);
      } else {
        setError(err instanceof ApiError ? errorMessage(err.detail, err.status) : errorMessage(undefined));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      <div>
        <h1 className="text-xl font-semibold">Anmelden</h1>
        <p className="mt-1 text-sm text-muted">Willkommen zurück.</p>
      </div>
      {params.get("reset") === "1" && (
        <Alert tone="success">Dein Passwort wurde geändert. Bitte melde dich neu an.</Alert>
      )}
      {error && <Alert>{error}</Alert>}
      <Field
        label="E-Mail-Adresse"
        type="email"
        autoComplete="email"
        required
        value={email}
        onChange={(e) => setEmail(e.target.value)}
      />
      <Field
        label="Passwort"
        type="password"
        autoComplete="current-password"
        required
        value={password}
        onChange={(e) => setPassword(e.target.value)}
      />
      {needsMfa && (
        <Field
          label="Bestätigungscode"
          hint="6-stelliger Code aus deiner Authenticator-App oder einer deiner Backup-Codes"
          autoComplete="one-time-code"
          autoCapitalize="none"
          spellCheck={false}
          maxLength={20}
          autoFocus
          value={totp}
          onChange={(e) => setTotp(e.target.value.trim())}
        />
      )}
      <Button type="submit" className="w-full" loading={busy}>
        Anmelden
      </Button>
      <div className="flex justify-between text-sm">
        <Link href="/forgot-password" className="text-brand-600 hover:underline">
          Passwort vergessen?
        </Link>
        <Link
          href={`/register${params.get("next") ? `?next=${encodeURIComponent(params.get("next")!)}` : ""}`}
          className="text-brand-600 hover:underline"
        >
          Konto erstellen
        </Link>
      </div>
    </form>
  );
}

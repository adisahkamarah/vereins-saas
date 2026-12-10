"use client";

import Link from "next/link";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { errorMessage } from "@/lib/messages";
import { Alert, Button, Field } from "@/components/ui";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  return (
    <form
      className="space-y-4"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        try {
          await api("/auth/password-reset/request", { method: "POST", body: { email } });
          setSent(true);
        } catch (err) {
          setError(err instanceof ApiError ? errorMessage(err.detail, err.status) : errorMessage(undefined));
        } finally {
          setBusy(false);
        }
      }}
    >
      <div>
        <h1 className="text-xl font-semibold">Passwort vergessen</h1>
        <p className="mt-1 text-sm text-muted">Wir schicken dir einen Link zum Zurücksetzen.</p>
      </div>
      {sent ? (
        <Alert tone="success">
          Wenn ein Konto zu dieser E-Mail-Adresse existiert, ist ein Link unterwegs. Er ist 1 Stunde gültig.
        </Alert>
      ) : (
        <>
          {error && <Alert>{error}</Alert>}
          <Field label="E-Mail-Adresse" type="email" autoComplete="email" required value={email}
            onChange={(e) => setEmail(e.target.value)} />
          <Button type="submit" className="w-full" loading={busy} disabled={!email.includes("@")}>
            Link anfordern
          </Button>
        </>
      )}
      <Link href="/login" className="block text-center text-sm text-brand-600 hover:underline">Zur Anmeldung</Link>
    </form>
  );
}

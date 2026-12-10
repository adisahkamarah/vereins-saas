"use client";

import Link from "next/link";
import { useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { errorMessage } from "@/lib/messages";
import { safeNext } from "@/lib/redirect";
import { MIN_PASSWORD } from "@/lib/constants";
import { useSession } from "@/lib/session";
import { Alert, Button, Field } from "@/components/ui";


export function RegisterForm() {
  const router = useRouter();
  const params = useSearchParams();
  const { refresh } = useSession();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const tooShort = password.length > 0 && password.length < MIN_PASSWORD;
  const mismatch = confirm.length > 0 && confirm !== password;

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (password.length < MIN_PASSWORD || password !== confirm) return;
    setBusy(true);
    setError(null);
    try {
      await api("/auth/register", { method: "POST", body: { name, email, password } });
      await api("/auth/login", { method: "POST", body: { email, password } });
      await refresh();
      router.replace(safeNext(params.get("next"), "/orgs/new"));
    } catch (err) {
      setError(err instanceof ApiError ? errorMessage(err.detail, err.status) : errorMessage(undefined));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      <div>
        <h1 className="text-xl font-semibold">Konto erstellen</h1>
        <p className="mt-1 text-sm text-muted">In wenigen Schritten zu deinem Verein.</p>
      </div>
      {error && <Alert>{error}</Alert>}
      <Field label="Name" autoComplete="name" required value={name} onChange={(e) => setName(e.target.value)} />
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
        autoComplete="new-password"
        required
        hint={`Mindestens ${MIN_PASSWORD} Zeichen`}
        error={tooShort ? `Mindestens ${MIN_PASSWORD} Zeichen` : undefined}
        value={password}
        onChange={(e) => setPassword(e.target.value)}
      />
      <Field
        label="Passwort wiederholen"
        type="password"
        autoComplete="new-password"
        required
        error={mismatch ? "Die Passwörter stimmen nicht überein" : undefined}
        value={confirm}
        onChange={(e) => setConfirm(e.target.value)}
      />
      <Button
        type="submit"
        className="w-full"
        loading={busy}
        disabled={!name || !email || password.length < MIN_PASSWORD || password !== confirm}
      >
        Konto erstellen
      </Button>
      <p className="text-center text-sm text-muted">
        Schon registriert?{" "}
        <Link href="/login" className="text-brand-600 hover:underline">
          Anmelden
        </Link>
      </p>
    </form>
  );
}

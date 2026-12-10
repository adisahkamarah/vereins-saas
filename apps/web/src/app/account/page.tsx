"use client";

import QRCode from "qrcode";
import { useState } from "react";
import { ShieldCheck } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { errorMessage } from "@/lib/messages";
import { useSession } from "@/lib/session";
import { Alert, Badge, Button, Card, Field, PageHeader } from "@/components/ui";

type Setup = { secret: string; otpauth_uri: string };

export default function AccountPage() {
  const { user, refresh } = useSession();
  const [setup, setSetup] = useState<Setup | null>(null);
  const [qr, setQr] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (!user) return null;

  async function start() {
    setError(null);
    setBusy(true);
    try {
      const s = await api<Setup>("/auth/2fa/setup", { method: "POST" });
      setSetup(s);
      // Rendered locally: the secret never leaves the browser for a QR service.
      setQr(await QRCode.toDataURL(s.otpauth_uri, { margin: 1, width: 192 }));
    } catch (e) {
      setError(e instanceof ApiError ? errorMessage(e.detail, e.status) : errorMessage(undefined));
    } finally {
      setBusy(false);
    }
  }

  async function enable(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await api("/auth/2fa/enable", { method: "POST", body: { code } });
      setSetup(null);
      setQr(null);
      await refresh();
    } catch (err) {
      const msg = err instanceof ApiError && err.detail === "invalid_code"
        ? "Der Code stimmt nicht. Bitte prüfe die Uhrzeit deines Geräts und versuche es erneut."
        : err instanceof ApiError ? errorMessage(err.detail, err.status) : errorMessage(undefined);
      setError(msg);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title="Mein Konto" description={`${user.name} · ${user.email}`} />
      <Card className="p-6">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <ShieldCheck className="size-5 text-brand-600" aria-hidden />
            <h2 className="font-semibold">Zwei-Faktor-Anmeldung</h2>
          </div>
          {user.mfa_enabled ? <Badge tone="success">Aktiv</Badge> : <Badge tone="warning">Nicht aktiv</Badge>}
        </div>
        <p className="mt-2 text-sm text-muted">
          Schützt dein Konto zusätzlich mit einem Code aus einer Authenticator-App. Für Vorstände und
          Kassenwarte dringend empfohlen.
        </p>
        {error && <div className="mt-4"><Alert>{error}</Alert></div>}
        {!user.mfa_enabled && !setup && (
          <Button className="mt-4" onClick={() => void start()} loading={busy}>Einrichten</Button>
        )}
        {setup && (
          <form className="mt-4 space-y-4" onSubmit={enable}>
            <ol className="list-decimal space-y-1 pl-5 text-sm">
              <li>Scanne den QR-Code mit deiner Authenticator-App.</li>
              <li>Gib den angezeigten 6-stelligen Code ein.</li>
            </ol>
            {qr && (
              // eslint-disable-next-line @next/next/no-img-element -- local data URL
              <img src={qr} alt="QR-Code für die Authenticator-App" className="size-48 rounded-lg border border-line" />
            )}
            <p className="text-xs text-muted">
              Kein Scan möglich? Schlüssel manuell eingeben:{" "}
              <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-ink" data-testid="totp-secret">
                {setup.secret}
              </code>
            </p>
            <Field label="Bestätigungscode" inputMode="numeric" autoComplete="one-time-code" maxLength={6}
              value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
            <Button type="submit" loading={busy} disabled={code.length !== 6}>Aktivieren</Button>
          </form>
        )}
      </Card>
    </>
  );
}

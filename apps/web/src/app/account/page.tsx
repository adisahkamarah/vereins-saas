"use client";

import QRCode from "qrcode";
import { useState } from "react";
import { ShieldCheck } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { errorMessage } from "@/lib/messages";
import { useSession } from "@/lib/session";
import { Alert, Badge, Button, Card, Field, PageHeader } from "@/components/ui";

type Setup = { secret: string; otpauth_uri: string };
type Confirm = "regenerate" | "disable" | null;

const LOW_BACKUP_CODES = 3;

function BackupCodes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  function download() {
    const blob = new Blob([`Vereins-SaaS Backup-Codes\n\n${codes.join("\n")}\n`], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "vereins-saas-backup-codes.txt";
    a.click();
    URL.revokeObjectURL(url);
  }
  return (
    <div className="mt-4 space-y-3" data-testid="backup-codes">
      <Alert tone="info">
        Speichere diese Backup-Codes jetzt an einem sicheren Ort. Sie werden nur dieses eine Mal
        angezeigt. Jeder Code funktioniert genau einmal, falls du keinen Zugriff auf deine
        Authenticator-App hast.
      </Alert>
      <ul className="grid grid-cols-2 gap-2 font-mono text-sm">
        {codes.map((c) => (
          <li key={c} className="rounded bg-slate-100 px-2 py-1 text-center">{c}</li>
        ))}
      </ul>
      <div className="flex gap-2">
        <Button variant="secondary" onClick={download}>Als Datei herunterladen</Button>
        <Button onClick={onDone}>Ich habe die Codes gesichert</Button>
      </div>
    </div>
  );
}

export default function AccountPage() {
  const { user, refresh } = useSession();
  const [setup, setSetup] = useState<Setup | null>(null);
  const [qr, setQr] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [confirm, setConfirm] = useState<Confirm>(null);
  const [password, setPassword] = useState("");
  const [confirmCode, setConfirmCode] = useState("");

  if (!user) return null;

  function failMessage(err: unknown): string {
    if (err instanceof ApiError && err.detail === "invalid_credentials") return "Das Passwort stimmt nicht.";
    return err instanceof ApiError ? errorMessage(err.detail, err.status) : errorMessage(undefined);
  }

  async function submitConfirm(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const body = { password, code: confirmCode };
      if (confirm === "regenerate") {
        const r = await api<{ backup_codes: string[] }>("/auth/2fa/backup-codes", { method: "POST", body });
        setCodes(r.backup_codes);
      } else {
        await api("/auth/2fa/disable", { method: "POST", body });
      }
      setConfirm(null);
      setPassword("");
      setConfirmCode("");
      await refresh();
    } catch (err) {
      setError(failMessage(err));
    } finally {
      setBusy(false);
    }
  }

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
      const r = await api<{ backup_codes: string[] }>("/auth/2fa/enable", { method: "POST", body: { code } });
      setCodes(r.backup_codes);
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
        {codes && <BackupCodes codes={codes} onDone={() => setCodes(null)} />}
        {user.mfa_enabled && !codes && (
          <div className="mt-4 space-y-3">
            {typeof user.backup_codes_remaining === "number" && (
              user.backup_codes_remaining <= LOW_BACKUP_CODES ? (
                <Alert tone="info">
                  Nur noch {user.backup_codes_remaining} unbenutzte Backup-Codes. Bitte erzeuge neue.
                </Alert>
              ) : (
                <p className="text-sm text-muted">
                  {user.backup_codes_remaining} unbenutzte Backup-Codes.
                </p>
              )
            )}
            {!confirm && (
              <div className="flex flex-wrap gap-2">
                <Button variant="secondary" onClick={() => { setError(null); setConfirm("regenerate"); }}>
                  Neue Backup-Codes erzeugen
                </Button>
                <Button variant="secondary" onClick={() => { setError(null); setConfirm("disable"); }}>
                  Zwei-Faktor-Anmeldung ausschalten
                </Button>
              </div>
            )}
            {confirm && (
              <form className="space-y-4" onSubmit={submitConfirm}>
                <p className="text-sm">
                  {confirm === "regenerate"
                    ? "Bestätige mit Passwort und Code. Alle bisherigen Backup-Codes werden ungültig."
                    : "Bestätige mit Passwort und Code. Dein Konto ist danach nur noch durch das Passwort geschützt."}
                </p>
                <Field label="Passwort" type="password" autoComplete="current-password"
                  value={password} onChange={(e) => setPassword(e.target.value)} />
                <Field label="Code oder Backup-Code" autoComplete="one-time-code" autoCapitalize="none"
                  spellCheck={false} maxLength={20}
                  value={confirmCode} onChange={(e) => setConfirmCode(e.target.value.trim())} />
                <div className="flex gap-2">
                  <Button type="submit" loading={busy} disabled={!password || confirmCode.length < 6}>
                    {confirm === "regenerate" ? "Neue Codes erzeugen" : "Ausschalten"}
                  </Button>
                  <Button variant="secondary" type="button" onClick={() => setConfirm(null)}>Abbrechen</Button>
                </div>
              </form>
            )}
          </div>
        )}
      </Card>
    </>
  );
}

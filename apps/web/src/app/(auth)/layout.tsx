import { Building2 } from "lucide-react";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center px-4 py-12">
      <div className="mb-8 flex items-center gap-2 text-ink">
        <span className="flex size-9 items-center justify-center rounded-lg bg-brand-600 text-white">
          <Building2 className="size-5" aria-hidden />
        </span>
        <span className="text-lg font-semibold tracking-tight">Vereins-SaaS</span>
      </div>
      <div className="w-full max-w-sm rounded-2xl border border-line bg-white p-6 shadow-sm sm:p-8">
        {children}
      </div>
      <p className="mt-6 max-w-sm text-center text-xs text-muted">
        Prototyp mit Testdaten. Bitte keine echten personenbezogenen Daten eingeben.
      </p>
    </div>
  );
}

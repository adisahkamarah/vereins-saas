import type { Metadata } from "next";
import { connection } from "next/server";
import "./globals.css";
import { SessionProvider } from "@/lib/session";

export const metadata: Metadata = {
  title: "Vereins-SaaS",
  description: "Verwaltung für Vereine",
  robots: { index: false, follow: false },
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  // Render per request: the CSP nonce (src/proxy.ts) is new for every page view, and
  // Next.js can only put it on its scripts when the page is rendered for that request.
  await connection();
  return (
    <html lang="de">
      <body className="min-h-screen font-sans">
        <SessionProvider>{children}</SessionProvider>
      </body>
    </html>
  );
}

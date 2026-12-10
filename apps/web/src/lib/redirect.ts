/** Only allow same-site relative paths as post-login targets (no open redirects). */
export function safeNext(next: string | null | undefined, fallback = "/orgs"): string {
  if (!next) return fallback;
  if (!next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) return fallback;
  if (/[\r\n]/.test(next)) return fallback;
  return next;
}

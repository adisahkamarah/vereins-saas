/**
 * The web app's Content-Security-Policy (increment 3.1).
 *
 * - Scripts: only those carrying this request's nonce ('strict-dynamic' lets them load
 *   Next.js's own chunks). No inline scripts, no eval outside development.
 * - Styles: own stylesheets plus nonce'd ones; no inline styles in the HTML. (Styles that
 *   React sets from script, such as tree indentation, are not affected by CSP.)
 * - Images: own, plus data: for the locally rendered 2FA QR code.
 * - No framing, no plugins, no foreign form targets; violations go to the backend log.
 */
export function buildCsp(nonce: string, dev = false): string {
  return [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
    `style-src 'self' 'nonce-${nonce}'`,
    "img-src 'self' data: blob:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
    "report-uri /api/csp-report",
  ].join("; ");
}

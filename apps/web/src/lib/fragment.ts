/**
 * Tokens for invitations and password resets arrive in the URL fragment (#token=...).
 * Browsers never send the fragment to a server, so tokens stay out of logs. After reading,
 * the fragment is removed from the address bar.
 */
export function readFragmentToken(storageKey?: string): string | null {
  if (typeof window === "undefined") return null;
  const match = window.location.hash.match(/token=([\w-]+)/);
  if (match) {
    window.history.replaceState(null, "", window.location.pathname + window.location.search);
    if (storageKey) sessionStorage.setItem(storageKey, match[1]);
    return match[1];
  }
  return storageKey ? sessionStorage.getItem(storageKey) : null;
}

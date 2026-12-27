// Shared cookie Secure-flag resolution used by both the Next.js middleware and
// BFF route handlers so the flag is consistent everywhere it is set.
export function cookieSecure(request) {
  const override = process.env.COOKIE_SECURE?.trim().toLowerCase();
  if (override === "false") return false;
  // Honor Secure cookies only when the request is actually over HTTPS or
  // behind a trusted TLS-terminating proxy. This prevents Secure cookies
  // from being set over plain HTTP (e.g. http://localhost:3000), which
  // browsers reject — the cookie would never be stored and every
  // state-changing request would fail CSRF validation.
  const isSecureRequest =
    request.nextUrl.protocol === "https:" ||
    request.headers.get("x-forwarded-proto") === "https";
  return isSecureRequest;
}

export function isHttps(request) {
  return cookieSecure(request);
}

export function hstsValue() {
  return "max-age=31536000; includeSubDomains";
}

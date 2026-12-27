import { NextResponse, type NextRequest } from "next/server";

const CSRF_COOKIE_NAME = "agentflow_csrf";
const CSRF_HEADER_NAME = "x-agentflow-csrf";
const STATE_CHANGING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

function getCsrfSecret(): string {
  const secret = process.env.CSRF_SECRET;
  if (!secret || secret.length < 32) {
    throw new Error("CSRF_SECRET must be set and at least 32 characters long.");
  }
  return secret;
}

const encoder = new TextEncoder();

async function importCsrfKey(): Promise<CryptoKey> {
  return crypto.subtle.importKey(
    "raw",
    encoder.encode(getCsrfSecret()),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign", "verify"],
  );
}

function b64urlToBytes(input: string): Uint8Array {
  // base64url -> base64
  let base64 = input.replace(/-/g, "+").replace(/_/g, "/");
  while (base64.length % 4) base64 += "=";
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

function bytesToB64url(bytes: Uint8Array): string {
  let binary = "";
  for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

async function signPayload(payload: string): Promise<string> {
  const key = await importCsrfKey();
  const sig = await crypto.subtle.sign("HMAC", key, encoder.encode(payload));
  return `${payload}.${bytesToB64url(new Uint8Array(sig))}`;
}

async function verifyCsrfToken(token: string): Promise<boolean> {
  const parts = token.split(".");
  if (parts.length !== 2) return false;
  const [payload, sigB64url] = parts;
  try {
    const key = await importCsrfKey();
    const sig = b64urlToBytes(sigB64url);
    return await crypto.subtle.verify(
      "HMAC",
      key,
      sig as BufferSource,
      encoder.encode(payload) as BufferSource,
    );
  } catch {
    return false;
  }
}

async function generateCsrfToken(): Promise<string> {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return signPayload(bytesToB64url(bytes));
}

// Constant-time comparison of two strings to avoid timing side-channels.
function timingSafeEqual(a: string, b: string): boolean {
  const ba = encoder.encode(a);
  const bb = encoder.encode(b);
  if (ba.length !== bb.length) return false;
  let diff = 0;
  for (let i = 0; i < ba.length; i++) diff |= ba[i] ^ bb[i];
  return diff === 0;
}

import { cookieSecure } from "@/lib/server/cookie-security.mjs";

function setSecurityHeaders(response: NextResponse, isHttps: boolean): void {
  response.headers.set("X-Frame-Options", "DENY");
  response.headers.set("X-Content-Type-Options", "nosniff");
  response.headers.set("Referrer-Policy", "strict-origin-when-cross-origin");
  response.headers.set(
    "Content-Security-Policy",
    "default-src 'self'; " +
      "script-src 'self' 'unsafe-inline'; " +
      "style-src 'self' 'unsafe-inline'; " +
      "img-src 'self' data:; " +
      "connect-src 'self'; " +
      "frame-ancestors 'none'; " +
      "base-uri 'self'; " +
      "form-action 'self';"
  );
  if (isHttps) {
    response.headers.set("Strict-Transport-Security", "max-age=31536000; includeSubDomains");
  }
}

export async function middleware(request: NextRequest): Promise<NextResponse> {
  const { pathname } = request.nextUrl;
  const isApi = pathname.startsWith("/api/");
  const isStateChanging = STATE_CHANGING_METHODS.has(request.method);
  const isHttps = cookieSecure(request);

  // State-changing BFF routes: enforce signed CSRF token + Origin validation.
  if (isApi && isStateChanging) {
    const cookieToken = request.cookies.get(CSRF_COOKIE_NAME)?.value ?? "";
    const headerToken = request.headers.get(CSRF_HEADER_NAME) ?? "";

    let csrfValid = false;
    if (cookieToken && headerToken && (await verifyCsrfToken(headerToken))) {
      csrfValid = timingSafeEqual(headerToken, cookieToken);
    }

    if (!csrfValid) {
      return NextResponse.json(
        { error: { code: "csrf_required", message: "CSRF token is required" } },
        { status: 403 },
      );
    }

    // Origin defense-in-depth: must be present and match the application origin.
    const origin = request.headers.get("origin");
    if (!origin || origin !== request.nextUrl.origin) {
      return NextResponse.json(
        { error: { code: "origin_required", message: "Origin header is required" } },
        { status: 403 },
      );
    }
  }

  const response = NextResponse.next();
  setSecurityHeaders(response, isHttps);

  // Set the CSRF cookie on page navigations (non-API GET) so the client can
  // read it via document.cookie and attach it to state-changing BFF requests.
  if (!isApi && request.method === "GET") {
    const existing = request.cookies.get(CSRF_COOKIE_NAME)?.value;
    if (!existing || !(await verifyCsrfToken(existing))) {
      response.cookies.set({
        name: CSRF_COOKIE_NAME,
        value: await generateCsrfToken(),
        httpOnly: false,
        sameSite: "lax",
        secure: isHttps,
        path: "/",
        maxAge: 60 * 60 * 24 * 7, // 7 days
      });
    }
  }

  return response;
}

export const config = {
  matcher: [
    /*
     * Match all request paths except for the ones starting with:
     * - _next/static (static files)
     * - _next/image (image optimization files)
     * - favicon.ico (favicon file)
     * - public folder files
     */
    "/((?!_next/static|_next/image|favicon.ico|/public/).*)",
  ],
};

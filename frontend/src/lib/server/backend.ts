import { cookies } from "next/headers";
import { NextResponse } from "next/server";

import { cookieSecure, hstsValue } from "@/lib/server/cookie-security.mjs";
import { resolveBackendBaseUrl } from "@/lib/server/backend-url";

const encoder = new TextEncoder();

function getCsrfSecret(): string {
  const secret = process.env.CSRF_SECRET;
  if (!secret || secret.length < 32) {
    throw new Error("CSRF_SECRET must be set and at least 32 characters long.");
  }
  return secret;
}

async function importCsrfKey(): Promise<CryptoKey> {
  return crypto.subtle.importKey(
    "raw",
    encoder.encode(getCsrfSecret()),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign", "verify"],
  );
}

function bytesToB64url(bytes: Uint8Array): string {
  let binary = "";
  for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export async function generateCsrfToken(): Promise<string> {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  const key = await importCsrfKey();
  const sig = await crypto.subtle.sign("HMAC", key, encoder.encode(bytesToB64url(bytes)));
  return `${bytesToB64url(bytes)}.${bytesToB64url(new Uint8Array(sig))}`;
}

export const SESSION_COOKIE_NAME = "agentflow_session";
export const CSRF_COOKIE_NAME = "agentflow_csrf";

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function getBackendBaseUrl(): string {
  return resolveBackendBaseUrl(process.env);
}

export function isSecureCookieEnabled(): boolean {
  return process.env.COOKIE_SECURE?.trim().toLowerCase() === "true" || process.env.NODE_ENV === "production";
}

export function cookieSecureFromRequest(request: { nextUrl: URL; headers: Headers }): boolean {
  return cookieSecure(request);
}

export function isValidUuid(value: string): boolean {
  return UUID_PATTERN.test(value);
}

export async function getSessionToken(): Promise<string | null> {
  const store = await cookies();
  return store.get(SESSION_COOKIE_NAME)?.value ?? null;
}

export async function getCsrfToken(): Promise<string | null> {
  const store = await cookies();
  return store.get(CSRF_COOKIE_NAME)?.value ?? null;
}

export function setSessionCookie(
  response: NextResponse,
  token: string,
  maxAgeSeconds: number,
  request?: { nextUrl: URL; headers: Headers },
): void {
  response.cookies.set({
    name: SESSION_COOKIE_NAME,
    value: token,
    httpOnly: true,
    sameSite: "lax",
    secure: request ? cookieSecure(request) : isSecureCookieEnabled(),
    path: "/",
    maxAge: maxAgeSeconds,
  });
}

export function setCsrfCookie(
  response: NextResponse,
  token: string,
  request?: { nextUrl: URL; headers: Headers },
): void {
  response.cookies.set({
    name: CSRF_COOKIE_NAME,
    value: token,
    httpOnly: false,
    sameSite: "lax",
    secure: request ? cookieSecure(request) : isSecureCookieEnabled(),
    path: "/",
    maxAge: 60 * 60 * 24 * 7, // 7 days
  });
}

export function clearSessionCookie(
  response: NextResponse,
  request?: { nextUrl: URL; headers: Headers },
): void {
  response.cookies.set({
    name: SESSION_COOKIE_NAME,
    value: "",
    httpOnly: true,
    sameSite: "lax",
    secure: request ? cookieSecure(request) : isSecureCookieEnabled(),
    path: "/",
    maxAge: 0,
  });
}

export function clearCsrfCookie(
  response: NextResponse,
  request?: { nextUrl: URL; headers: Headers },
): void {
  response.cookies.set({
    name: CSRF_COOKIE_NAME,
    value: "",
    httpOnly: false,
    sameSite: "lax",
    secure: request ? cookieSecure(request) : isSecureCookieEnabled(),
    path: "/",
    maxAge: 0,
  });
}

export function jsonError(status: number, code: string, message: string): NextResponse {
  return NextResponse.json({ error: { code, message } }, { status });
}

export function setSecurityHeaders(
  response: NextResponse,
  isSecure: boolean = isSecureCookieEnabled(),
): void {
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
  if (isSecure) {
    response.headers.set("Strict-Transport-Security", hstsValue());
  }
}

export async function forwardToBackend(
  path: string,
  options: RequestInit & { token?: string | null } = {}
): Promise<Response> {
  const { token, headers: rawHeaders, ...rest } = options;
  const headers = new Headers(rawHeaders);

  if (rest.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  return fetch(`${getBackendBaseUrl()}${path}`, {
    ...rest,
    headers,
    cache: "no-store",
  });
}

export async function proxyJsonResponse(
  backendResponse: Response,
  options: { clearCookieOn401?: boolean; request?: { nextUrl: URL; headers: Headers } } = {}
): Promise<NextResponse> {
  if (backendResponse.status === 204) {
    return new NextResponse(null, { status: 204 });
  }

  const contentType = backendResponse.headers.get("content-type") ?? "";
  let body: unknown;
  if (contentType.includes("application/json")) {
    body = await backendResponse.json();
  } else {
    body = {
      error: {
        code: `http_${backendResponse.status}`,
        message: "Unexpected response from backend service",
      },
    };
  }

  const response = NextResponse.json(body, { status: backendResponse.status });
  const isSecure = options.request ? cookieSecure(options.request) : isSecureCookieEnabled();
  setSecurityHeaders(response, isSecure);
  if (options.clearCookieOn401 && backendResponse.status === 401) {
    clearSessionCookie(response, options.request);
  }
  return response;
}

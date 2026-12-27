import assert from "node:assert/strict";
import test from "node:test";
import { createHmac } from "node:crypto";
import { NextRequest } from "next/server";
import { middleware } from "../src/middleware.ts";

const CSRF_COOKIE_NAME = "agentflow_csrf";
const CSRF_HEADER_NAME = "x-agentflow-csrf";
const SECRET = "test-csrf-secret-0123456789abcdef0123456789abcdef";
process.env.CSRF_SECRET = SECRET;

function signPayload(payload: string): string {
  const mac = createHmac("sha256", SECRET);
  mac.update(payload);
  return `${payload}.${mac.digest("base64url")}`;
}

function makeRequest({
  method = "POST",
  pathname = "/api/auth/login",
  cookieToken = "",
  headerToken = "",
  origin = "http://localhost:3000",
  https = false,
}: {
  method?: string;
  pathname?: string;
  cookieToken?: string;
  headerToken?: string;
  origin?: string;
  https?: boolean;
} = {}): NextRequest {
  const headers: Record<string, string> = {};
  if (cookieToken) headers.cookie = `${CSRF_COOKIE_NAME}=${cookieToken}`;
  if (headerToken) headers[CSRF_HEADER_NAME] = headerToken;
  if (origin) headers.origin = origin;
  if (https) headers["x-forwarded-proto"] = "https";

  const url = `http${https ? "s" : ""}://localhost:3000${pathname}`;
  return new NextRequest(url, { method, headers });
}

test("state-changing API request without CSRF tokens returns 403", async () => {
  const req = makeRequest({ method: "POST", cookieToken: "", headerToken: "" });
  const res = await middleware(req);
  assert.equal(res.status, 403);
  const body = await res.json();
  assert.equal(body.error.code, "csrf_required");
});

test("state-changing API request with valid matching CSRF tokens passes", async () => {
  const token = signPayload("abc123");
  const req = makeRequest({
    method: "POST",
    cookieToken: token,
    headerToken: token,
    origin: "http://localhost:3000",
  });
  const res = await middleware(req);
  assert.equal(res.status, 200);
});

test("state-changing API request with mismatched cookie/header tokens returns 403", async () => {
  const cookieToken = signPayload("cookie");
  const headerToken = signPayload("header");
  const req = makeRequest({
    method: "POST",
    cookieToken,
    headerToken,
    origin: "http://localhost:3000",
  });
  const res = await middleware(req);
  assert.equal(res.status, 403);
  const body = await res.json();
  assert.equal(body.error.code, "csrf_required");
});

test("state-changing API request with tampered header token returns 403", async () => {
  const cookieToken = signPayload("abc123");
  const req = makeRequest({
    method: "POST",
    cookieToken,
    headerToken: cookieToken + ".tampered",
    origin: "http://localhost:3000",
  });
  const res = await middleware(req);
  assert.equal(res.status, 403);
});

test("state-changing API request with mismatched origin returns 403", async () => {
  const token = signPayload("abc123");
  const req = makeRequest({
    method: "POST",
    cookieToken: token,
    headerToken: token,
    origin: "http://evil.example.com",
  });
  const res = await middleware(req);
  assert.equal(res.status, 403);
  const body = await res.json();
  assert.equal(body.error.code, "origin_required");
});

test("state-changing API request over https with matching origin passes", async () => {
  const token = signPayload("abc123");
  const req = makeRequest({
    method: "POST",
    pathname: "/api/auth/login",
    cookieToken: token,
    headerToken: token,
    origin: "https://localhost:3000",
    https: true,
  });
  const res = await middleware(req);
  assert.equal(res.status, 200);
});

test("state-changing API request with missing origin header returns 403", async () => {
  const token = signPayload("abc123");
  const req = makeRequest({
    method: "POST",
    cookieToken: token,
    headerToken: token,
    origin: "",
  });
  const res = await middleware(req);
  assert.equal(res.status, 403);
  const body = await res.json();
  assert.equal(body.error.code, "origin_required");
});

test("GET page navigation does not enforce CSRF and sets security headers", async () => {
  const req = makeRequest({ method: "GET", pathname: "/" });
  const res = await middleware(req);
  assert.equal(res.status, 200);
  assert.equal(res.headers.get("x-frame-options"), "DENY");
  assert.equal(res.headers.get("x-content-type-options"), "nosniff");
  assert.equal(
    res.headers.get("referrer-policy"),
    "strict-origin-when-cross-origin"
  );
  assert.match(res.headers.get("content-security-policy")!, /frame-ancestors 'none'/);
  assert.match(res.headers.get("set-cookie")!, /agentflow_csrf=/);
});

test("GET page navigation over HTTP does NOT set Secure flag on CSRF cookie", async () => {
  const req = makeRequest({ method: "GET", pathname: "/" }); // http by default
  const res = await middleware(req);
  assert.equal(res.status, 200);
  const setCookie = res.headers.get("set-cookie")!;
  assert.match(setCookie, /agentflow_csrf=/);
  assert.doesNotMatch(setCookie, /;\s*Secure/);
});

test("GET page navigation sets CSRF cookie with Secure flag over HTTPS", async () => {
  const req = makeRequest({ method: "GET", pathname: "/", https: true });
  const res = await middleware(req);
  assert.equal(res.status, 200);
  assert.match(res.headers.get("set-cookie")!, /agentflow_csrf=/);
  assert.match(res.headers.get("set-cookie")!, /;\s*Secure/);
});

test("GET request over https sets HSTS header", async () => {
  const req = makeRequest({ method: "GET", pathname: "/", https: true });
  const res = await middleware(req);
  assert.match(
    res.headers.get("strict-transport-security")!,
    /max-age=31536000; includeSubDomains/
  );
});

test("CSP permits Next.js inline hydration scripts while keeping frame-ancestors", async () => {
  const req = makeRequest({ method: "GET", pathname: "/" });
  const res = await middleware(req);
  const csp = res.headers.get("content-security-policy")!;
  // Next.js ships its hydration bootstrap as inline <script> tags; a CSP
  // without 'unsafe-inline' (or nonces) blocks all of them, so the app
  // renders but never hydrates — every button becomes dead.
  assert.match(csp, /script-src 'self' 'unsafe-inline'/);
  assert.match(csp, /frame-ancestors 'none'/);
  assert.match(csp, /style-src 'self' 'unsafe-inline'/);
});

test("BFF proxy responses emit the same hydration-safe CSP", async () => {
  const { setSecurityHeaders } = await import("../src/lib/server/backend.ts");
  const { NextResponse } = await import("next/server");
  const response = NextResponse.json({ ok: true });
  setSecurityHeaders(response, false);
  const csp = response.headers.get("content-security-policy")!;
  assert.match(csp, /script-src 'self' 'unsafe-inline'/);
  assert.match(csp, /frame-ancestors 'none'/);
});

test("POST /api/auth/register without CSRF token returns 403", async () => {
  const req = makeRequest({
    method: "POST",
    pathname: "/api/auth/register",
    cookieToken: "",
    headerToken: "",
  });
  const res = await middleware(req);
  assert.equal(res.status, 403);
  const body = await res.json();
  assert.equal(body.error.code, "csrf_required");
});

test("POST /api/auth/register with valid CSRF token and matching origin passes", async () => {
  const token = signPayload("abc123");
  const req = makeRequest({
    method: "POST",
    pathname: "/api/auth/register",
    cookieToken: token,
    headerToken: token,
    origin: "http://localhost:3000",
  });
  const res = await middleware(req);
  assert.equal(res.status, 200);
});

test("POST /api/auth/logout without CSRF token returns 403", async () => {
  const req = makeRequest({
    method: "POST",
    pathname: "/api/auth/logout",
    cookieToken: "",
    headerToken: "",
  });
  const res = await middleware(req);
  assert.equal(res.status, 403);
  const body = await res.json();
  assert.equal(body.error.code, "csrf_required");
});

test("POST /api/auth/logout with valid CSRF token and matching origin passes", async () => {
  const token = signPayload("abc123");
  const req = makeRequest({
    method: "POST",
    pathname: "/api/auth/logout",
    cookieToken: token,
    headerToken: token,
    origin: "http://localhost:3000",
  });
  const res = await middleware(req);
  assert.equal(res.status, 200);
});

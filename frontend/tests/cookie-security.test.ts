import assert from "node:assert/strict";
import test from "node:test";

import {
  cookieSecure,
  isHttps,
} from "../src/lib/server/cookie-security.mjs";
import {
  setCsrfCookie,
  clearCsrfCookie,
} from "../src/lib/server/backend.ts";

function makeHttpRequest() {
  return {
    nextUrl: new URL("http://localhost:3000/"),
    headers: new Headers(),
  } as unknown as { nextUrl: URL; headers: Headers };
}

function makeHttpsRequest() {
  return {
    nextUrl: new URL("https://localhost:3000/"),
    headers: new Headers(),
  } as unknown as { nextUrl: URL; headers: Headers };
}

test("cookieSecure returns false for plain HTTP with COOKIE_SECURE=true", () => {
  process.env.COOKIE_SECURE = "true";
  assert.equal(cookieSecure(makeHttpRequest()), false);
});

test("cookieSecure returns true for HTTPS with COOKIE_SECURE=true", () => {
  process.env.COOKIE_SECURE = "true";
  assert.equal(cookieSecure(makeHttpsRequest()), true);
});

test("cookieSecure returns false for plain HTTP with no COOKIE_SECURE", () => {
  delete process.env.COOKIE_SECURE;
  assert.equal(cookieSecure(makeHttpRequest()), false);
});

test("cookieSecure returns true for HTTPS with no COOKIE_SECURE", () => {
  delete process.env.COOKIE_SECURE;
  assert.equal(cookieSecure(makeHttpsRequest()), true);
});

test("cookieSecure returns false for plain HTTP with COOKIE_SECURE=false", () => {
  process.env.COOKIE_SECURE = "false";
  assert.equal(cookieSecure(makeHttpRequest()), false);
});

test("cookieSecure returns false for HTTPS with COOKIE_SECURE=false", () => {
  process.env.COOKIE_SECURE = "false";
  assert.equal(cookieSecure(makeHttpsRequest()), false);
});

test("cookieSecure returns true when a TLS proxy sets x-forwarded-proto https", () => {
  process.env.COOKIE_SECURE = "true";
  const request = {
    nextUrl: new URL("http://localhost:3000/"),
    headers: new Headers({ "x-forwarded-proto": "https" }),
  } as unknown as { nextUrl: URL; headers: Headers };
  assert.equal(cookieSecure(request), true);
});

test("cookieSecure returns false when x-forwarded-proto is http", () => {
  process.env.COOKIE_SECURE = "true";
  const request = {
    nextUrl: new URL("http://localhost:3000/"),
    headers: new Headers({ "x-forwarded-proto": "http" }),
  } as unknown as { nextUrl: URL; headers: Headers };
  assert.equal(cookieSecure(request), false);
});

test("isHttps mirrors cookieSecure for HTTP", () => {
  process.env.COOKIE_SECURE = "true";
  assert.equal(isHttps(makeHttpRequest()), false);
});

test("isHttps mirrors cookieSecure for HTTPS", () => {
  process.env.COOKIE_SECURE = "true";
  assert.equal(isHttps(makeHttpsRequest()), true);
});

test("setCsrfCookie does not set Secure flag over HTTP", () => {
  const response = new Response(null, { status: 200 });
  const headers = new Headers(response.headers);
  const mockResponse = {
    headers,
    cookies: {
      set: (opts: { name: string; value: string; path?: string; httpOnly?: boolean; sameSite?: string; secure?: boolean; maxAge?: number }) => {
        const parts = [`${opts.name}=${opts.value}`];
        if (opts.httpOnly) parts.push("HttpOnly");
        if (opts.sameSite) parts.push(`SameSite=${opts.sameSite}`);
        if (opts.secure) parts.push("Secure");
        if (opts.maxAge !== undefined) parts.push(`Max-Age=${opts.maxAge}`);
        headers.append("set-cookie", parts.join("; "));
      },
    },
  } as unknown as Response & { cookies: { set: (opts: Record<string, unknown>) => void } };

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  (setCsrfCookie as any)(mockResponse, "test-token", makeHttpRequest());
  const setCookie = headers.get("set-cookie")!;
  assert.match(setCookie, /agentflow_csrf=test-token/);
  assert.doesNotMatch(setCookie, /;\s*Secure/);
});

test("setCsrfCookie sets Secure flag over HTTPS", () => {
  const headers = new Headers();
  const mockResponse = {
    headers,
    cookies: {
      set: (opts: Record<string, unknown>) => {
        const parts = [`${opts.name as string}=${opts.value as string}`];
        if (opts.httpOnly) parts.push("HttpOnly");
        if (opts.sameSite) parts.push(`SameSite=${opts.sameSite as string}`);
        if (opts.secure) parts.push("Secure");
        if (opts.maxAge !== undefined) parts.push(`Max-Age=${opts.maxAge}`);
        headers.append("set-cookie", parts.join("; "));
      },
    },
  } as unknown as Response & { cookies: { set: (opts: Record<string, unknown>) => void } };

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  (setCsrfCookie as any)(mockResponse, "test-token", makeHttpsRequest());
  const setCookie = headers.get("set-cookie")!;
  assert.match(setCookie, /agentflow_csrf=test-token/);
  assert.match(setCookie, /;\s*Secure/);
});

test("clearCsrfCookie does not set Secure flag over HTTP", () => {
  const headers = new Headers();
  const mockResponse = {
    headers,
    cookies: {
      set: (opts: Record<string, unknown>) => {
        const parts = [`${opts.name as string}=${opts.value as string}`];
        if (opts.httpOnly) parts.push("HttpOnly");
        if (opts.sameSite) parts.push(`SameSite=${opts.sameSite as string}`);
        if (opts.secure) parts.push("Secure");
        if (opts.maxAge !== undefined) parts.push(`Max-Age=${opts.maxAge}`);
        headers.append("set-cookie", parts.join("; "));
      },
    },
  } as unknown as Response & { cookies: { set: (opts: Record<string, unknown>) => void } };

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  (clearCsrfCookie as any)(mockResponse, makeHttpRequest());
  const setCookie = headers.get("set-cookie")!;
  assert.match(setCookie, /agentflow_csrf=/);
  assert.doesNotMatch(setCookie, /;\s*Secure/);
  assert.match(setCookie, /Max-Age=0/);
});

test("clearCsrfCookie sets Secure flag over HTTPS", () => {
  const headers = new Headers();
  const mockResponse = {
    headers,
    cookies: {
      set: (opts: Record<string, unknown>) => {
        const parts = [`${opts.name as string}=${opts.value as string}`];
        if (opts.httpOnly) parts.push("HttpOnly");
        if (opts.sameSite) parts.push(`SameSite=${opts.sameSite as string}`);
        if (opts.secure) parts.push("Secure");
        if (opts.maxAge !== undefined) parts.push(`Max-Age=${opts.maxAge}`);
        headers.append("set-cookie", parts.join("; "));
      },
    },
  } as unknown as Response & { cookies: { set: (opts: Record<string, unknown>) => void } };

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  (clearCsrfCookie as any)(mockResponse, makeHttpsRequest());
  const setCookie = headers.get("set-cookie")!;
  assert.match(setCookie, /agentflow_csrf=/);
  assert.match(setCookie, /;\s*Secure/);
});

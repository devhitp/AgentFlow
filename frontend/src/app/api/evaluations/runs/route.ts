import { NextRequest } from "next/server";
import { forwardToBackend, getSessionToken, jsonError, proxyJsonResponse } from "@/lib/server/backend";

export async function GET(req: NextRequest) {
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  const qs = req.nextUrl.searchParams.toString();
  const resp = await forwardToBackend(`/api/v1/evaluations/runs${qs ? `?${qs}` : ""}`, {
    method: "GET",
    token,
  });
  return proxyJsonResponse(resp, { clearCookieOn401: true });
}

export async function POST(req: NextRequest) {
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  const body = await req.text();
  const headers: Record<string, string> = {};
  const idem = req.headers.get("Idempotency-Key");
  if (idem) headers["Idempotency-Key"] = idem;
  const resp = await forwardToBackend("/api/v1/evaluations/runs", {
    method: "POST",
    token,
    body,
    headers,
  });
  return proxyJsonResponse(resp, { clearCookieOn401: true });
}

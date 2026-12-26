import { NextRequest } from "next/server";
import { forwardToBackend, getSessionToken, jsonError, proxyJsonResponse } from "@/lib/server/backend";

export async function POST(req: NextRequest) {
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  const body = await req.text();
  const resp = await forwardToBackend("/api/v1/evaluations/compare", {
    method: "POST",
    token,
    body,
  });
  return proxyJsonResponse(resp, { clearCookieOn401: true });
}

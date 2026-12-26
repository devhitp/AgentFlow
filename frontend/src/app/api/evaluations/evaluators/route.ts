import { forwardToBackend, getSessionToken, jsonError, proxyJsonResponse } from "@/lib/server/backend";

export async function GET() {
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  const resp = await forwardToBackend("/api/v1/evaluations/evaluators", { method: "GET", token });
  return proxyJsonResponse(resp, { clearCookieOn401: true });
}

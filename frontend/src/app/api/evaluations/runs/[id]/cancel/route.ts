import { NextRequest } from "next/server";
import {
  forwardToBackend,
  getSessionToken,
  isValidUuid,
  jsonError,
  proxyJsonResponse,
} from "@/lib/server/backend";

export async function POST(_req: NextRequest, ctx: { params: Promise<{ id: string }> }) {
  const { id } = await ctx.params;
  if (!isValidUuid(id)) return jsonError(400, "invalid_id", "Invalid run ID");
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  const resp = await forwardToBackend(`/api/v1/evaluations/runs/${id}/cancel`, {
    method: "POST",
    token,
  });
  return proxyJsonResponse(resp, { clearCookieOn401: true });
}

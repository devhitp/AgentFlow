import { NextRequest } from "next/server";
import {
  forwardToBackend,
  getSessionToken,
  isValidUuid,
  jsonError,
  proxyJsonResponse,
} from "@/lib/server/backend";

export async function GET(req: NextRequest, ctx: { params: Promise<{ id: string }> }) {
  const { id } = await ctx.params;
  if (!isValidUuid(id)) return jsonError(400, "invalid_id", "Invalid dataset ID");
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  const qs = req.nextUrl.searchParams.toString();
  const resp = await forwardToBackend(
    `/api/v1/evaluations/datasets/${id}/cases${qs ? `?${qs}` : ""}`,
    { method: "GET", token }
  );
  return proxyJsonResponse(resp, { clearCookieOn401: true });
}

export async function POST(req: NextRequest, ctx: { params: Promise<{ id: string }> }) {
  const { id } = await ctx.params;
  if (!isValidUuid(id)) return jsonError(400, "invalid_id", "Invalid dataset ID");
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  const body = await req.text();
  const resp = await forwardToBackend(`/api/v1/evaluations/datasets/${id}/cases`, {
    method: "POST",
    token,
    body,
  });
  return proxyJsonResponse(resp, { clearCookieOn401: true });
}

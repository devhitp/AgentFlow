import { NextRequest } from "next/server";
import {
  forwardToBackend,
  getSessionToken,
  isValidUuid,
  jsonError,
  proxyJsonResponse,
} from "@/lib/server/backend";

export async function GET(_req: NextRequest, ctx: { params: Promise<{ id: string }> }) {
  const { id } = await ctx.params;
  if (!isValidUuid(id)) return jsonError(400, "invalid_id", "Invalid dataset ID");
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  const resp = await forwardToBackend(`/api/v1/evaluations/datasets/${id}`, {
    method: "GET",
    token,
  });
  return proxyJsonResponse(resp, { clearCookieOn401: true });
}

export async function PATCH(req: NextRequest, ctx: { params: Promise<{ id: string }> }) {
  const { id } = await ctx.params;
  if (!isValidUuid(id)) return jsonError(400, "invalid_id", "Invalid dataset ID");
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  const body = await req.text();
  const resp = await forwardToBackend(`/api/v1/evaluations/datasets/${id}`, {
    method: "PATCH",
    token,
    body,
  });
  return proxyJsonResponse(resp, { clearCookieOn401: true });
}

export async function DELETE(_req: NextRequest, ctx: { params: Promise<{ id: string }> }) {
  const { id } = await ctx.params;
  if (!isValidUuid(id)) return jsonError(400, "invalid_id", "Invalid dataset ID");
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  const resp = await forwardToBackend(`/api/v1/evaluations/datasets/${id}`, {
    method: "DELETE",
    token,
  });
  return proxyJsonResponse(resp, { clearCookieOn401: true });
}

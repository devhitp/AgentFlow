import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";

import {
  forwardToBackend,
  getSessionToken,
  isValidUuid,
  jsonError,
  proxyJsonResponse,
} from "@/lib/server/backend";

interface RouteContext {
  params: Promise<{ id: string }>;
}

export async function GET(_request: NextRequest, context: RouteContext): Promise<NextResponse> {
  const { id } = await context.params;
  if (!isValidUuid(id)) return jsonError(400, "invalid_document_id", "Invalid document identifier");
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  try {
    const res = await forwardToBackend(`/api/v1/documents/${id}`, { method: "GET", token });
    return proxyJsonResponse(res, { clearCookieOn401: true });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

export async function DELETE(_request: NextRequest, context: RouteContext): Promise<NextResponse> {
  const { id } = await context.params;
  if (!isValidUuid(id)) return jsonError(400, "invalid_document_id", "Invalid document identifier");
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  try {
    const res = await forwardToBackend(`/api/v1/documents/${id}`, { method: "DELETE", token });
    return proxyJsonResponse(res, { clearCookieOn401: true });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

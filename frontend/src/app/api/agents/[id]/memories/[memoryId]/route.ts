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
  params: Promise<{ id: string; memoryId: string }>;
}

export async function GET(_request: NextRequest, context: RouteContext): Promise<NextResponse> {
  const { id, memoryId } = await context.params;
  if (!isValidUuid(id) || !isValidUuid(memoryId)) {
    return jsonError(400, "invalid_id", "Invalid identifier");
  }
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  try {
    const res = await forwardToBackend(`/api/v1/agents/${id}/memories/${memoryId}`, {
      method: "GET",
      token,
    });
    return proxyJsonResponse(res, { clearCookieOn401: true });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

export async function PATCH(request: NextRequest, context: RouteContext): Promise<NextResponse> {
  const { id, memoryId } = await context.params;
  if (!isValidUuid(id) || !isValidUuid(memoryId)) {
    return jsonError(400, "invalid_id", "Invalid identifier");
  }
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  try {
    const body = await request.text();
    const res = await forwardToBackend(`/api/v1/agents/${id}/memories/${memoryId}`, {
      method: "PATCH",
      token,
      body,
    });
    return proxyJsonResponse(res, { clearCookieOn401: true });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

export async function DELETE(_request: NextRequest, context: RouteContext): Promise<NextResponse> {
  const { id, memoryId } = await context.params;
  if (!isValidUuid(id) || !isValidUuid(memoryId)) {
    return jsonError(400, "invalid_id", "Invalid identifier");
  }
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  try {
    const res = await forwardToBackend(`/api/v1/agents/${id}/memories/${memoryId}`, {
      method: "DELETE",
      token,
    });
    return proxyJsonResponse(res, { clearCookieOn401: true });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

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
  if (!isValidUuid(id)) return jsonError(400, "invalid_agent_id", "Invalid agent identifier");
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  try {
    const res = await forwardToBackend(`/api/v1/agents/${id}/knowledge`, { method: "GET", token });
    return proxyJsonResponse(res, { clearCookieOn401: true });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

export async function PUT(request: NextRequest, context: RouteContext): Promise<NextResponse> {
  const { id } = await context.params;
  if (!isValidUuid(id)) return jsonError(400, "invalid_agent_id", "Invalid agent identifier");
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  try {
    const body = await request.text();
    const res = await forwardToBackend(`/api/v1/agents/${id}/knowledge`, {
      method: "PUT",
      token,
      body,
    });
    return proxyJsonResponse(res, { clearCookieOn401: true });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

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

export async function GET(request: NextRequest, context: RouteContext): Promise<NextResponse> {
  const { id } = await context.params;
  if (!isValidUuid(id)) return jsonError(400, "invalid_agent_id", "Invalid agent identifier");
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");

  const params = new URLSearchParams();
  for (const key of ["limit", "offset", "memory_type", "is_active"]) {
    const val = request.nextUrl.searchParams.get(key);
    if (val !== null) params.set(key, val);
  }
  const query = params.toString();

  try {
    const res = await forwardToBackend(
      `/api/v1/agents/${id}/memories${query ? `?${query}` : ""}`,
      { method: "GET", token }
    );
    return proxyJsonResponse(res, { clearCookieOn401: true });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

export async function POST(request: NextRequest, context: RouteContext): Promise<NextResponse> {
  const { id } = await context.params;
  if (!isValidUuid(id)) return jsonError(400, "invalid_agent_id", "Invalid agent identifier");
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  try {
    const body = await request.text();
    const res = await forwardToBackend(`/api/v1/agents/${id}/memories`, {
      method: "POST",
      token,
      body,
    });
    return proxyJsonResponse(res, { clearCookieOn401: true });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

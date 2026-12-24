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
  if (!isValidUuid(id)) {
    return jsonError(400, "invalid_execution_id", "Invalid workflow execution identifier");
  }

  const token = await getSessionToken();
  if (!token) {
    return jsonError(401, "authentication_required", "Authentication required");
  }

  const query = request.nextUrl.searchParams.toString();
  const path = query
    ? `/api/v1/workflow-executions/${id}/events?${query}`
    : `/api/v1/workflow-executions/${id}/events`;

  try {
    const backendResponse = await forwardToBackend(path, { method: "GET", token });
    return proxyJsonResponse(backendResponse, { clearCookieOn401: true });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

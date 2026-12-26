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
  if (!isValidUuid(id)) return jsonError(400, "invalid_org_id", "Invalid organization ID");
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  const qs = request.nextUrl.searchParams.toString();
  try {
    const res = await forwardToBackend(
      `/api/v1/organizations/${id}/audit-logs${qs ? `?${qs}` : ""}`,
      { method: "GET", token }
    );
    return proxyJsonResponse(res, { clearCookieOn401: true });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

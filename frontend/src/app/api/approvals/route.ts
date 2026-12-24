import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";

import {
  forwardToBackend,
  getSessionToken,
  jsonError,
  proxyJsonResponse,
} from "@/lib/server/backend";

export async function GET(request: NextRequest): Promise<NextResponse> {
  const token = await getSessionToken();
  if (!token) {
    return jsonError(401, "authentication_required", "Authentication required");
  }

  const query = request.nextUrl.searchParams.toString();
  const path = query ? `/api/v1/approvals?${query}` : "/api/v1/approvals";

  try {
    const backendResponse = await forwardToBackend(path, { method: "GET", token });
    return proxyJsonResponse(backendResponse, { clearCookieOn401: true });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

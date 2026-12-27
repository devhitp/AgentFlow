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

  try {
    const backendResponse = await forwardToBackend("/api/v1/auth/me", {
      method: "GET",
      token,
    });
    return proxyJsonResponse(backendResponse, { clearCookieOn401: true, request });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

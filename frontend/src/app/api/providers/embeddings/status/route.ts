import { NextResponse } from "next/server";

import {
  forwardToBackend,
  getSessionToken,
  jsonError,
  proxyJsonResponse,
} from "@/lib/server/backend";

export async function GET(): Promise<NextResponse> {
  const token = await getSessionToken();
  if (!token) {
    return jsonError(401, "authentication_required", "Authentication required");
  }

  try {
    const backendResponse = await forwardToBackend("/api/v1/providers/embeddings/status", {
      method: "GET",
      token,
    });
    return proxyJsonResponse(backendResponse, { clearCookieOn401: true });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

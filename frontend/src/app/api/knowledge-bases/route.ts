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

  const limit = request.nextUrl.searchParams.get("limit") ?? "20";
  const offset = request.nextUrl.searchParams.get("offset") ?? "0";
  const query = new URLSearchParams({ limit, offset }).toString();

  try {
    const backendResponse = await forwardToBackend(`/api/v1/knowledge-bases?${query}`, {
      method: "GET",
      token,
    });
    return proxyJsonResponse(backendResponse, { clearCookieOn401: true });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

export async function POST(request: NextRequest): Promise<NextResponse> {
  const token = await getSessionToken();
  if (!token) {
    return jsonError(401, "authentication_required", "Authentication required");
  }

  try {
    const body = await request.text();
    const backendResponse = await forwardToBackend("/api/v1/knowledge-bases", {
      method: "POST",
      token,
      body,
    });
    return proxyJsonResponse(backendResponse, { clearCookieOn401: true });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

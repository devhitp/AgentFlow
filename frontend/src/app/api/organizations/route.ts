import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";

import {
  forwardToBackend,
  getSessionToken,
  jsonError,
  proxyJsonResponse,
} from "@/lib/server/backend";

export async function GET(): Promise<NextResponse> {
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  try {
    const res = await forwardToBackend("/api/v1/organizations", { method: "GET", token });
    return proxyJsonResponse(res, { clearCookieOn401: true });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

export async function POST(request: NextRequest): Promise<NextResponse> {
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");
  try {
    const body = await request.text();
    const res = await forwardToBackend("/api/v1/organizations", { method: "POST", token, body });
    return proxyJsonResponse(res, { clearCookieOn401: true });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";

import {
  forwardToBackend,
  getBackendBaseUrl,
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
    return jsonError(400, "invalid_kb_id", "Invalid knowledge base identifier");
  }
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");

  const limit = request.nextUrl.searchParams.get("limit") ?? "20";
  const offset = request.nextUrl.searchParams.get("offset") ?? "0";
  const query = new URLSearchParams({ limit, offset }).toString();

  try {
    const res = await forwardToBackend(`/api/v1/knowledge-bases/${id}/documents?${query}`, {
      method: "GET",
      token,
    });
    return proxyJsonResponse(res, { clearCookieOn401: true });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

export async function POST(request: NextRequest, context: RouteContext): Promise<NextResponse> {
  const { id } = await context.params;
  if (!isValidUuid(id)) {
    return jsonError(400, "invalid_kb_id", "Invalid knowledge base identifier");
  }
  const token = await getSessionToken();
  if (!token) return jsonError(401, "authentication_required", "Authentication required");

  try {
    const incomingForm = await request.formData();
    const res = await fetch(`${getBackendBaseUrl()}/api/v1/knowledge-bases/${id}/documents`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: incomingForm,
      cache: "no-store",
    });
    return proxyJsonResponse(res, { clearCookieOn401: true });
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

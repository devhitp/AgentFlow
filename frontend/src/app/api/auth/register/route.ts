import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";

import { forwardToBackend, jsonError, proxyJsonResponse } from "@/lib/server/backend";

export async function POST(request: NextRequest): Promise<NextResponse> {
  try {
    const body = await request.text();
    const backendResponse = await forwardToBackend("/api/v1/auth/register", {
      method: "POST",
      body,
    });
    return proxyJsonResponse(backendResponse);
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

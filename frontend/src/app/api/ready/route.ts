import { NextResponse } from "next/server";

import { forwardToBackend, jsonError, proxyJsonResponse } from "@/lib/server/backend";

export async function GET(): Promise<NextResponse> {
  try {
    const backendResponse = await forwardToBackend("/ready", { method: "GET" });
    return proxyJsonResponse(backendResponse);
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

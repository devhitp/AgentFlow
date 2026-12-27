import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";

import {
  forwardToBackend,
  generateCsrfToken,
  jsonError,
  proxyJsonResponse,
  setCsrfCookie,
  setSessionCookie,
} from "@/lib/server/backend";

interface BackendTokenPayload {
  access_token?: string;
  token_type?: string;
  expires_in?: number;
}

export async function POST(request: NextRequest): Promise<NextResponse> {
  try {
    const body = await request.text();
    const backendResponse = await forwardToBackend("/api/v1/auth/login", {
      method: "POST",
      body,
    });

    if (!backendResponse.ok) {
      return proxyJsonResponse(backendResponse);
    }

    const tokenData = (await backendResponse.json()) as BackendTokenPayload;
    if (!tokenData.access_token || typeof tokenData.expires_in !== "number") {
      return jsonError(502, "invalid_auth_response", "Received an invalid authentication response");
    }

    const response = NextResponse.json(
      { authenticated: true, expires_in: tokenData.expires_in },
      { status: 200 }
    );
    setSessionCookie(response, tokenData.access_token, tokenData.expires_in, request);

    // Rotate CSRF token on every successful login to bind the session to a
    // fresh token (L-05: always rotate, not only when an existing token exists).
    setCsrfCookie(response, await generateCsrfToken(), request);

    return response;
  } catch {
    return jsonError(502, "backend_unavailable", "Unable to reach the AgentFlow API service");
  }
}

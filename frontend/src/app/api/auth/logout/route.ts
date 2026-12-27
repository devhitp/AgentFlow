import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";

import { clearCsrfCookie, clearSessionCookie } from "@/lib/server/backend";

export async function POST(request: NextRequest): Promise<NextResponse> {
  const response = NextResponse.json({ authenticated: false }, { status: 200 });
  clearSessionCookie(response, request);
  clearCsrfCookie(response, request);
  return response;
}

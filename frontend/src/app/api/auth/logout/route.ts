import { NextResponse } from "next/server";

import { clearSessionCookie } from "@/lib/server/backend";

export async function POST(): Promise<NextResponse> {
  const response = NextResponse.json({ authenticated: false }, { status: 200 });
  clearSessionCookie(response);
  return response;
}

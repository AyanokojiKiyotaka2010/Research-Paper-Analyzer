import { NextRequest } from "next/server";
import { ACCESS_COOKIE } from "@/lib/config";

/**
 * Reads the httpOnly access-token cookie from an incoming request, for
 * forwarding to the backend as a Bearer token. Returns null if absent —
 * callers should respond 401 rather than calling the backend with no auth.
 */
export function getAccessToken(req: NextRequest): string | null {
  return req.cookies.get(ACCESS_COOKIE)?.value ?? null;
}

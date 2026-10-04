import { NextRequest, NextResponse } from "next/server";
import { ACCESS_COOKIE, BACKEND_URL, REFRESH_COOKIE } from "@/lib/config";

export async function POST(req: NextRequest) {
  const refreshToken = req.cookies.get(REFRESH_COOKIE)?.value;
  if (!refreshToken) {
    return NextResponse.json({ detail: "No refresh token" }, { status: 401 });
  }

  const res = await fetch(`${BACKEND_URL}/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refreshToken }),
  });

  if (!res.ok) {
    const error = await res.json();
    return NextResponse.json(error, { status: res.status });
  }

  // Backend rotates on every refresh: old refresh token is revoked and a
  // brand new access+refresh pair is issued. Both cookies must be updated
  // or the next refresh call will fail with a revoked-token error.
  const { access_token, refresh_token } = await res.json();

  const response = NextResponse.json({ ok: true });
  response.cookies.set(ACCESS_COOKIE, access_token, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    maxAge: 15 * 60,
  });
  response.cookies.set(REFRESH_COOKIE, refresh_token, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    maxAge: 30 * 24 * 60 * 60,
  });

  return response;
}

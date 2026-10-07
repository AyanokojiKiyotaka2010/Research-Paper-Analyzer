import { NextRequest, NextResponse } from "next/server";
import { BACKEND_URL } from "@/lib/config";
import { getAccessToken } from "@/lib/server-auth";

export async function POST(req: NextRequest) {
  const token = getAccessToken(req);
  if (!token) {
    return NextResponse.json({ detail: "Not authenticated" }, { status: 401 });
  }

  // Forward the multipart form data as-is — don't re-parse and
  // reconstruct it, just pass the raw body through to the backend.
  const formData = await req.formData();

  const res = await fetch(`${BACKEND_URL}/papers/ingest/upload`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: formData,
  });

  const data = await res.json();
  return NextResponse.json(data, { status: res.status });
}

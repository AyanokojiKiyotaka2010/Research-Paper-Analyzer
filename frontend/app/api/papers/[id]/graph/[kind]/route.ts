import { NextRequest, NextResponse } from "next/server";
import { BACKEND_URL } from "@/lib/config";
import { getAccessToken } from "@/lib/server-auth";

// Whitelist the graph kind rather than interpolating arbitrary path
// segments into the backend URL.
const ALLOWED_KINDS = new Set(["dependencies", "references"]);

export async function GET(
  req: NextRequest,
  { params }: { params: Promise<{ id: string; kind: string }> },
) {
  const token = getAccessToken(req);
  if (!token) {
    return NextResponse.json({ detail: "Not authenticated" }, { status: 401 });
  }

  const { id, kind } = await params;
  if (!ALLOWED_KINDS.has(kind)) {
    return NextResponse.json({ detail: "Unknown graph type" }, { status: 404 });
  }

  const res = await fetch(`${BACKEND_URL}/papers/${encodeURIComponent(id)}/graph/${kind}`, {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });

  const data = await res.json();
  return NextResponse.json(data, { status: res.status });
}

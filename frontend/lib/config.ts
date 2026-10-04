// Server-side only — the actual FastAPI backend URL.
// This is never exposed to the browser; all client calls go through
// Next.js API routes (app/api/auth/*), which proxy to this.
export const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

export const ACCESS_COOKIE = "access_token";
export const REFRESH_COOKIE = "refresh_token";

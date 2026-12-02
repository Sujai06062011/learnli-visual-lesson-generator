import { NextResponse } from "next/server";
import { cookieName, passwordRequired, sessionToken, tokensMatch } from "@/lib/session";

const attempts = new Map<string, { count: number; resetAt: number }>();

export async function POST(request: Request) {
  if (!passwordRequired()) {
    return NextResponse.json({ ok: true, required: false });
  }
  const ip = request.headers.get("x-forwarded-for")?.split(",")[0]?.trim() || "local";
  const now = Date.now();
  const record = attempts.get(ip);
  if (record && record.resetAt > now && record.count >= 8) {
    return NextResponse.json({ detail: "Too many attempts. Wait a few minutes." }, { status: 429 });
  }
  const body = (await request.json().catch(() => ({}))) as { password?: string };
  const supplied = sessionToken(body.password || "");
  const expected = sessionToken(process.env.TEAM_ACCESS_PASSWORD || "");
  if (!tokensMatch(supplied, expected)) {
    const current = attempts.get(ip);
    attempts.set(ip, {
      count: current && current.resetAt > now ? current.count + 1 : 1,
      resetAt: now + 10 * 60 * 1000,
    });
    return NextResponse.json({ detail: "That password is not correct." }, { status: 401 });
  }
  attempts.delete(ip);
  const response = NextResponse.json({ ok: true });
  response.cookies.set(cookieName(), expected, {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: 60 * 60 * 12,
  });
  return response;
}

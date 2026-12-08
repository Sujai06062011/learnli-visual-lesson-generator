import { NextResponse } from "next/server";
import { cookieName, expectedUsername, namesMatch, passwordRequired, signSession, tokensMatch } from "@/lib/session";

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
  const body = (await request.json().catch(() => ({}))) as { username?: string; password?: string };
  const username = (body.username || "").trim();
  const password = body.password || "";
  const locked = expectedUsername();
  const passwordMatches = tokensMatch(
    signSession(username || " ", password),
    signSession(username || " ", process.env.TEAM_ACCESS_PASSWORD || ""),
  );
  const usernameMatches = Boolean(username) && username.length <= 80 && (!locked || namesMatch(username, locked));
  if (!usernameMatches || !passwordMatches) {
    const current = attempts.get(ip);
    attempts.set(ip, {
      count: current && current.resetAt > now ? current.count + 1 : 1,
      resetAt: now + 10 * 60 * 1000,
    });
    return NextResponse.json({ detail: "That username or password is not correct." }, { status: 401 });
  }
  attempts.delete(ip);
  const response = NextResponse.json({ ok: true, username });
  response.cookies.set(cookieName(), signSession(username, process.env.TEAM_ACCESS_PASSWORD || ""), {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: 60 * 60 * 12,
  });
  return response;
}

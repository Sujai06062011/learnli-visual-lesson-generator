import { NextResponse } from "next/server";
import { backendOrigin, ensureBackend } from "@/lib/backend";
import { crossSiteWrite } from "@/lib/same-origin";
import { cookieName, passwordRequired, sessionSecret, signSession, tokensMatch } from "@/lib/session";

const attempts = new Map<string, { count: number; resetAt: number }>();

export async function POST(request: Request) {
  if (crossSiteWrite(request)) {
    return NextResponse.json({ detail: "Sign-in has to come from this site." }, { status: 403 });
  }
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
  let upstream: Response;
  try {
    await ensureBackend();
    const headers = new Headers({ "content-type": "application/json" });
    if (process.env.INTERNAL_API_TOKEN) headers.set("x-internal-token", process.env.INTERNAL_API_TOKEN);
    upstream = await fetch(`${backendOrigin()}/api/accounts/login`, {
      method: "POST",
      headers,
      body: JSON.stringify({ username: body.username || "", password: body.password || "" }),
    });
  } catch {
    return NextResponse.json({ detail: "The account service is not available." }, { status: 503 });
  }
  const data = (await upstream.json().catch(() => ({}))) as {
    id?: string;
    username?: string;
    detail?: string;
    account_mode?: string;
  };
  const typedName = (body.username || "").trim();
  const typedPassword = body.password || "";
  const sharedPassword = process.env.TEAM_ACCESS_PASSWORD || "";
  const sharedStillOpens = data.account_mode !== undefined && data.account_mode !== "ready";
  if (
    (!upstream.ok || !data.username) &&
    sharedStillOpens &&
    typedName &&
    sharedPassword &&
    tokensMatch(typedPassword, sharedPassword)
  ) {
    data.id = "";
    data.username = typedName;
    upstream = new Response(null, { status: 200 });
  }
  if (!upstream.ok || !data.username) {
    const current = attempts.get(ip);
    attempts.set(ip, {
      count: current && current.resetAt > now ? current.count + 1 : 1,
      resetAt: now + 10 * 60 * 1000,
    });
    return NextResponse.json(
      { detail: typeof data.detail === "string" ? data.detail : "That username or password is not correct." },
      { status: upstream.status || 401 },
    );
  }
  const secret = sessionSecret();
  if (!secret) {
    return NextResponse.json({ detail: "Sign-in is not configured on this server." }, { status: 503 });
  }
  attempts.delete(ip);
  const response = NextResponse.json({ ok: true, username: data.username });
  response.cookies.set(cookieName(), signSession({ id: data.id || "", username: data.username }, secret), {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: 60 * 60 * 12,
  });
  return response;
}

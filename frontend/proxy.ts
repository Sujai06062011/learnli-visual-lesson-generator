import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";
import { cookieName, passwordRequired, sessionToken, tokensMatch } from "./lib/session";

export function proxy(request: NextRequest) {
  if (!passwordRequired()) return NextResponse.next();
  const { pathname } = request.nextUrl;
  if (pathname.startsWith("/login") || pathname.startsWith("/api/auth")) {
    return NextResponse.next();
  }
  const cookie = request.cookies.get(cookieName())?.value || "";
  const expected = sessionToken(process.env.TEAM_ACCESS_PASSWORD || "");
  if (cookie && tokensMatch(cookie, expected)) return NextResponse.next();
  if (pathname.startsWith("/api/")) {
    return NextResponse.json({ detail: "Sign in required." }, { status: 401 });
  }
  const url = request.nextUrl.clone();
  url.pathname = "/login";
  url.searchParams.set("next", pathname);
  return NextResponse.redirect(url);
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};

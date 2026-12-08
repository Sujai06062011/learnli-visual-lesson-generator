import { NextResponse } from "next/server";
import { cookies } from "next/headers";
import { cookieName, passwordRequired, readSession, sessionSecret } from "@/lib/session";

export async function GET() {
  if (!passwordRequired()) {
    return NextResponse.json({ username: null, id: null });
  }
  const cookie = (await cookies()).get(cookieName())?.value || "";
  const user = readSession(cookie, sessionSecret());
  return NextResponse.json({ username: user?.username ?? null, id: user?.id ?? null });
}

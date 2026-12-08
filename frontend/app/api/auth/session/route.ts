import { NextResponse } from "next/server";
import { cookies } from "next/headers";
import { cookieName, passwordRequired, readSession } from "@/lib/session";

export async function GET() {
  if (!passwordRequired()) {
    return NextResponse.json({ username: null });
  }
  const cookie = (await cookies()).get(cookieName())?.value || "";
  const username = readSession(cookie, process.env.TEAM_ACCESS_PASSWORD || "");
  return NextResponse.json({ username });
}

import { NextRequest, NextResponse } from "next/server";
import { backendOrigin, ensureBackend } from "@/lib/backend";
import { crossSiteWrite } from "@/lib/same-origin";
import { cookieName, headerSafe, readSession, sessionSecret } from "@/lib/session";

export const dynamic = "force-dynamic";
export const maxDuration = 120;

async function forward(request: NextRequest, path: string[]) {
  if (crossSiteWrite(request)) {
    return NextResponse.json({ detail: "This action has to come from this site." }, { status: 403 });
  }
  try {
    await ensureBackend();
  } catch (error) {
    const message = error instanceof Error ? error.message : "The generation service is unavailable.";
    return NextResponse.json({ detail: message }, { status: 503 });
  }
  const target = new URL(`/api/${path.join("/")}`, backendOrigin());
  target.search = request.nextUrl.search;
  const headers = new Headers();
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);
  if (process.env.INTERNAL_API_TOKEN) headers.set("x-internal-token", process.env.INTERNAL_API_TOKEN);
  const user = readSession(request.cookies.get(cookieName())?.value || "", sessionSecret());
  if (user) {
    headers.set("x-actor-id", headerSafe(user.id));
    headers.set("x-actor-name", headerSafe(user.username));
  }
  const method = request.method;
  const hasBody = method !== "GET" && method !== "HEAD";
  const response = await fetch(target, {
    method,
    headers,
    body: hasBody ? request.body : undefined,
    duplex: "half",
  } as RequestInit);
  const outgoing = new Headers();
  for (const key of ["content-type", "content-disposition", "cache-control", "content-security-policy", "x-content-type-options"]) {
    const value = response.headers.get(key);
    if (value) outgoing.set(key, value);
  }
  return new NextResponse(response.body, { status: response.status, headers: outgoing });
}

type Context = { params: Promise<{ path: string[] }> };

export async function GET(request: NextRequest, context: Context) {
  const { path } = await context.params;
  return forward(request, path);
}
export async function POST(request: NextRequest, context: Context) {
  const { path } = await context.params;
  return forward(request, path);
}
export async function PATCH(request: NextRequest, context: Context) {
  const { path } = await context.params;
  return forward(request, path);
}
export async function DELETE(request: NextRequest, context: Context) {
  const { path } = await context.params;
  return forward(request, path);
}

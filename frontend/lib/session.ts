import { createHmac, timingSafeEqual } from "node:crypto";

const COOKIE = "learnli_team";
const TWELVE_HOURS = 60 * 60 * 12 * 1000;

export type SessionUser = { id: string; username: string };

export function cookieName() {
  return COOKIE;
}

export function passwordRequired() {
  return Boolean(process.env.TEAM_ACCESS_PASSWORD) || process.env.AUTH_ACCOUNTS === "1";
}

export function sessionSecret() {
  return process.env.SESSION_SECRET || process.env.INTERNAL_API_TOKEN || process.env.TEAM_ACCESS_PASSWORD || "";
}

export function signSession(user: SessionUser, secret: string) {
  const payload = Buffer.from(
    JSON.stringify({ id: user.id, username: user.username, exp: Date.now() + TWELVE_HOURS }),
  ).toString("base64url");
  const signature = createHmac("sha256", secret).update(`learnli-session-v3\n${payload}`).digest("hex");
  return `${payload}.${signature}`;
}

export function readSession(cookie: string, secret: string): SessionUser | null {
  if (!cookie || !secret) return null;
  const dot = cookie.indexOf(".");
  if (dot <= 0) return null;
  const payload = cookie.slice(0, dot);
  const expected = `${payload}.${createHmac("sha256", secret).update(`learnli-session-v3\n${payload}`).digest("hex")}`;
  if (!tokensMatch(cookie, expected)) return null;
  try {
    const parsed = JSON.parse(Buffer.from(payload, "base64url").toString("utf8")) as {
      id?: unknown;
      username?: unknown;
      exp?: unknown;
    };
    if (typeof parsed.username !== "string" || !parsed.username || parsed.username.length > 80) return null;
    if (typeof parsed.exp !== "number" || parsed.exp < Date.now()) return null;
    return { id: typeof parsed.id === "string" ? parsed.id : "", username: parsed.username };
  } catch {
    return null;
  }
}

export function tokensMatch(received: string, expected: string) {
  const left = Buffer.from(received);
  const right = Buffer.from(expected);
  return left.length === right.length && timingSafeEqual(left, right);
}

export function headerSafe(value: string) {
  return value.replace(/[^\x20-\x7E]/g, "").slice(0, 80);
}

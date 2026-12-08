import { createHmac, timingSafeEqual } from "node:crypto";

const COOKIE = "learnli_team";

export function cookieName() {
  return COOKIE;
}

export function passwordRequired() {
  return Boolean(process.env.TEAM_ACCESS_PASSWORD);
}

export function expectedUsername() {
  return (process.env.TEAM_ACCESS_USERNAME || "").trim();
}

export function signSession(username: string, password: string) {
  const name = username.trim();
  const signature = createHmac("sha256", password).update(`learnli-session-v2\n${name}`).digest("hex");
  return `${Buffer.from(name, "utf8").toString("base64url")}.${signature}`;
}

export function readSession(cookie: string, password: string) {
  const dot = cookie.indexOf(".");
  if (dot <= 0) return null;
  const encoded = cookie.slice(0, dot);
  let name = "";
  try {
    name = Buffer.from(encoded, "base64url").toString("utf8");
  } catch {
    return null;
  }
  if (!name || name.length > 80) return null;
  const expected = signSession(name, password);
  if (!tokensMatch(cookie, expected)) return null;
  const locked = expectedUsername();
  if (locked && !namesMatch(name, locked)) return null;
  return name;
}

export function namesMatch(supplied: string, expected: string) {
  const left = Buffer.from(supplied.trim().toLowerCase());
  const right = Buffer.from(expected.trim().toLowerCase());
  return left.length === right.length && left.length > 0 && timingSafeEqual(left, right);
}

export function tokensMatch(received: string, expected: string) {
  const left = Buffer.from(received);
  const right = Buffer.from(expected);
  return left.length === right.length && timingSafeEqual(left, right);
}

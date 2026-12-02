import { createHmac, timingSafeEqual } from "node:crypto";

const COOKIE = "learnli_team";

export function cookieName() {
  return COOKIE;
}

export function sessionToken(password: string) {
  return createHmac("sha256", password).update("learnli-session-v1").digest("hex");
}

export function tokensMatch(received: string, expected: string) {
  const left = Buffer.from(received);
  const right = Buffer.from(expected);
  return left.length === right.length && timingSafeEqual(left, right);
}

export function passwordRequired() {
  return Boolean(process.env.TEAM_ACCESS_PASSWORD);
}

export function crossSiteWrite(request: Request) {
  const site = request.headers.get("sec-fetch-site");
  if (!site || site === "same-origin" || site === "none") return false;
  const method = request.method.toUpperCase();
  return method !== "GET" && method !== "HEAD";
}

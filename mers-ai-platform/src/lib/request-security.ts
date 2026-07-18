import "server-only";

export function validateJsonMutation(request: Request): Response | null {
  const requestOrigin = new URL(request.url).origin;
  const origin = request.headers.get("origin");
  const fetchSite = request.headers.get("sec-fetch-site");
  const contentType = request.headers.get("content-type")?.split(";", 1)[0].trim().toLowerCase();

  if (origin !== requestOrigin || fetchSite !== "same-origin") {
    return Response.json({ detail: "Cross-origin request rejected." }, { status: 403 });
  }
  if (contentType !== "application/json") {
    return Response.json({ detail: "Content-Type must be application/json." }, { status: 415 });
  }
  return null;
}

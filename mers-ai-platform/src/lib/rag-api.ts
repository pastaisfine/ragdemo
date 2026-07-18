import "server-only";

const DEFAULT_RAG_API_URL = "http://127.0.0.1:8000";

export const RAG_API_URL = (
  process.env.RAG_API_URL ?? DEFAULT_RAG_API_URL
).replace(/\/+$/, "");

export function ragApiUrl(path: string): string {
  return `${RAG_API_URL}${path.startsWith("/") ? path : `/${path}`}`;
}

export function clientResponse(upstream: Response): Response {
  const headers = new Headers();
  for (const name of ["content-type", "cache-control", "x-accel-buffering"]) {
    const value = upstream.headers.get(name);
    if (value) headers.set(name, value);
  }
  return new Response(upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers,
  });
}

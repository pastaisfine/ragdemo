import "server-only";

import { createHash } from "node:crypto";
import { cookies } from "next/headers";

import { ragApiUrl } from "@/lib/rag-api";

export const callCookieOptions = {
  httpOnly: true,
  sameSite: "strict" as const,
  secure: process.env.NODE_ENV === "production",
  path: "/api/voice",
};

export function callTokenCookie(incidentId: string) {
  const key = createHash("sha256").update(incidentId).digest("hex").slice(0, 32);
  return `mers_call_token_${key}`;
}

export async function callFetch(incidentId: string, path: string, init?: RequestInit) {
  const token = (await cookies()).get(callTokenCookie(incidentId))?.value;
  if (!token) {
    return Response.json({ detail: "Voice session is no longer available." }, { status: 401 });
  }
  const headers = new Headers(init?.headers);
  headers.set("Authorization", `Bearer ${token}`);
  return fetch(ragApiUrl(path), { ...init, headers, cache: "no-store" });
}

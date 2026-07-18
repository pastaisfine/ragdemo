import { NextResponse } from "next/server";

import { callCookieOptions, callTokenCookie } from "@/lib/call-api";
import { ragApiUrl } from "@/lib/rag-api";
import { validateJsonMutation } from "@/lib/request-security";
import type { CreateSessionRequest } from "@/types/voice";

interface BackendSession {
  incident_id: string;
  session_id: string;
  call_token: string;
  expires_at: string;
  status: string;
}

export const dynamic = "force-dynamic";

export async function POST(request: Request) {
  const rejection = validateJsonMutation(request);
  if (rejection) return rejection;

  let body: CreateSessionRequest;
  try {
    body = (await request.json()) as CreateSessionRequest;
  } catch {
    return Response.json({ detail: "Invalid session request." }, { status: 400 });
  }
  if (
    !body ||
    !["en", "ms"].includes(body.language) ||
    body.consent?.accepted !== true ||
    body.consent.version !== "training-v1"
  ) {
    return Response.json(
      { detail: "Explicit simulation consent and a supported language are required." },
      { status: 400 }
    );
  }

  try {
    const upstream = await fetch(ragApiUrl("/voice/sessions"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      cache: "no-store",
    });
    if (!upstream.ok) {
      return new Response(upstream.body, {
        status: upstream.status,
        headers: { "Content-Type": upstream.headers.get("content-type") ?? "application/json" },
      });
    }

    const session = (await upstream.json()) as BackendSession;
    const response = NextResponse.json(
      {
        incident_id: session.incident_id,
        session_id: session.session_id,
        expires_at: session.expires_at,
        status: session.status,
      },
      { status: upstream.status }
    );
    response.cookies.set(callTokenCookie(session.incident_id), session.call_token, {
      ...callCookieOptions,
      expires: new Date(session.expires_at),
    });
    return response;
  } catch {
    return Response.json({ detail: "Voice service unavailable." }, { status: 503 });
  }
}

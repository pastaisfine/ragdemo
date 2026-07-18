import { callFetch } from "@/lib/call-api";
import { validateJsonMutation } from "@/lib/request-security";

interface BackendTicket {
  ticket: string;
  expires_at: string;
}

export const dynamic = "force-dynamic";

function publicVoiceSocketUrl(incidentId: string): URL {
  const configured = process.env.VOICE_PUBLIC_WS_URL ?? process.env.NEXT_PUBLIC_VOICE_WS_URL;
  if (!configured) throw new Error("Public voice WebSocket URL is not configured.");

  const url = new URL(configured);
  const localhost = url.hostname === "localhost" || url.hostname === "127.0.0.1" || url.hostname === "[::1]";
  if (url.protocol !== "wss:" && !(url.protocol === "ws:" && localhost)) {
    throw new Error("Public voice WebSocket URL must use wss (or ws on localhost). ");
  }
  url.pathname = `/voice/sessions/${encodeURIComponent(incidentId)}/audio`;
  url.search = "";
  url.hash = "";
  return url;
}

export async function POST(
  request: Request,
  { params }: { params: Promise<{ incidentId: string }> }
) {
  const { incidentId } = await params;
  const rejection = validateJsonMutation(request);
  if (rejection) {
    rejection.headers.set("Cache-Control", "no-store");
    return rejection;
  }
  try {
    const upstream = await callFetch(
      incidentId,
      `/voice/sessions/${encodeURIComponent(incidentId)}/socket-ticket`,
      { method: "POST" }
    );
    if (!upstream.ok) {
      return new Response(upstream.body, {
        status: upstream.status,
        headers: {
          "Content-Type": upstream.headers.get("content-type") ?? "application/json",
          "Cache-Control": "no-store",
        },
      });
    }
    const ticket = (await upstream.json()) as BackendTicket;
    const socketUrl = publicVoiceSocketUrl(incidentId);
    socketUrl.searchParams.set("ticket", ticket.ticket);
    return Response.json(
      { url: socketUrl.toString(), expires_at: ticket.expires_at },
      { headers: { "Cache-Control": "no-store" } }
    );
  } catch {
    return Response.json(
      { detail: "Voice service unavailable." },
      { status: 503, headers: { "Cache-Control": "no-store" } }
    );
  }
}

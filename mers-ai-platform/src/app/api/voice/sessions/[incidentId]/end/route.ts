import { cookies } from "next/headers";

import { callCookieOptions, callFetch, callTokenCookie } from "@/lib/call-api";
import { clientResponse } from "@/lib/rag-api";
import { validateJsonMutation } from "@/lib/request-security";

export const dynamic = "force-dynamic";

export async function POST(
  request: Request,
  { params }: { params: Promise<{ incidentId: string }> }
) {
  const { incidentId } = await params;
  const rejection = validateJsonMutation(request);
  if (rejection) return rejection;
  const cookieName = callTokenCookie(incidentId);
  try {
    const upstream = await callFetch(
      incidentId,
      `/voice/sessions/${encodeURIComponent(incidentId)}/end`,
      { method: "POST" }
    );
    (await cookies()).set(cookieName, "", { ...callCookieOptions, maxAge: 0 });
    return clientResponse(upstream);
  } catch {
    (await cookies()).set(cookieName, "", { ...callCookieOptions, maxAge: 0 });
    return Response.json({ detail: "Voice service unavailable." }, { status: 503 });
  }
}

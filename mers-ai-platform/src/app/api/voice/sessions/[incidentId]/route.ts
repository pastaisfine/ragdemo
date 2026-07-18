import { callFetch } from "@/lib/call-api";
import { clientResponse } from "@/lib/rag-api";

export const dynamic = "force-dynamic";

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ incidentId: string }> }
) {
  const { incidentId } = await params;
  try {
    return clientResponse(
      await callFetch(incidentId, `/voice/sessions/${encodeURIComponent(incidentId)}`)
    );
  } catch {
    return Response.json({ detail: "Voice service unavailable." }, { status: 503 });
  }
}

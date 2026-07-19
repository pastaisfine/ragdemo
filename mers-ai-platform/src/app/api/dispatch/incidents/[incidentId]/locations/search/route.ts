import { dispatcherError, dispatcherFetch } from "@/lib/dispatcher-api";
import { clientResponse } from "@/lib/rag-api";

export const dynamic = "force-dynamic";

export async function GET(
  request: Request,
  { params }: { params: Promise<{ incidentId: string }> }
) {
  const { incidentId } = await params;
  const query = new URL(request.url).searchParams.get("q")?.trim() ?? "";
  if (query.length < 2 || query.length > 256) {
    return Response.json({ detail: "Location query must be 2-256 characters." }, { status: 400 });
  }
  try {
    return clientResponse(
      await dispatcherFetch(
        `/dispatch/incidents/${encodeURIComponent(incidentId)}/locations/search?q=${encodeURIComponent(query)}`
      )
    );
  } catch (error) {
    return dispatcherError(error);
  }
}

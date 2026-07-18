import { dispatcherError, dispatcherFetch } from "@/lib/dispatcher-api";
import { clientResponse } from "@/lib/rag-api";

export const dynamic = "force-dynamic";

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ incidentId: string }> }
) {
  const { incidentId } = await params;
  try {
    return clientResponse(
      await dispatcherFetch(`/dispatch/incidents/${encodeURIComponent(incidentId)}`)
    );
  } catch (error) {
    return dispatcherError(error);
  }
}

import { dispatcherError, dispatcherFetch } from "@/lib/dispatcher-api";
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
  try {
    return clientResponse(
      await dispatcherFetch(
        `/dispatch/incidents/${encodeURIComponent(incidentId)}/stop-agent`,
        { method: "POST" }
      )
    );
  } catch (error) {
    return dispatcherError(error);
  }
}

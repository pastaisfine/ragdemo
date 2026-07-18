import { dispatcherError, dispatcherFetch } from "@/lib/dispatcher-api";
import { clientResponse } from "@/lib/rag-api";

export const dynamic = "force-dynamic";

export async function GET(request: Request) {
  const requestedLimit = new URL(request.url).searchParams.get("limit") ?? "100";
  const limit = Math.min(100, Math.max(1, Number.parseInt(requestedLimit, 10) || 100));
  try {
    return clientResponse(await dispatcherFetch(`/dispatch/incidents?limit=${limit}`));
  } catch (error) {
    return dispatcherError(error);
  }
}

import { dispatcherError, dispatcherFetch } from "@/lib/dispatcher-api";
import { clientResponse } from "@/lib/rag-api";

export const dynamic = "force-dynamic";

export async function GET(request: Request) {
  const rawCursor = new URL(request.url).searchParams.get("cursor") ?? "0";
  const cursor = Math.max(0, Number.parseInt(rawCursor, 10) || 0);
  try {
    return clientResponse(await dispatcherFetch(`/dispatch/events?cursor=${cursor}`));
  } catch (error) {
    return dispatcherError(error);
  }
}

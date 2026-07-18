import { clientResponse, ragApiUrl } from "@/lib/rag-api";

export const dynamic = "force-dynamic";

export async function GET() {
  try {
    return clientResponse(
      await fetch(ragApiUrl("/voice/readiness"), { cache: "no-store" })
    );
  } catch {
    return Response.json(
      {
        ready: false,
        missing: [],
        persistence_ready: false,
        issues: ["service_unreachable"],
        assemblyai_model: "",
        cartesia_model: "",
      },
      { status: 503 }
    );
  }
}

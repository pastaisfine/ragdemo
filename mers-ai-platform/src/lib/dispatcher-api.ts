import "server-only";

import { ragApiUrl } from "@/lib/rag-api";
import { createClient } from "@/lib/supabase/server";

export class DispatcherAuthError extends Error {
  constructor(
    public status: number,
    message: string
  ) {
    super(message);
  }
}

export async function dispatcherFetch(path: string, init?: RequestInit) {
  const supabase = await createClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();
  if (!user) throw new DispatcherAuthError(401, "Authentication required.");

  const roles = user.app_metadata?.roles;
  if (!Array.isArray(roles) || !roles.includes("dispatcher")) {
    throw new DispatcherAuthError(403, "Dispatcher role required.");
  }

  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session?.access_token) {
    throw new DispatcherAuthError(401, "Authentication required.");
  }

  const headers = new Headers(init?.headers);
  headers.set("Authorization", `Bearer ${session.access_token}`);
  return fetch(ragApiUrl(path), { ...init, headers, cache: "no-store" });
}

export function dispatcherError(error: unknown): Response {
  if (error instanceof DispatcherAuthError) {
    return Response.json({ detail: error.message }, { status: error.status });
  }
  const message = error instanceof Error ? error.message : "Dispatcher service unavailable.";
  return Response.json({ detail: message }, { status: 503 });
}

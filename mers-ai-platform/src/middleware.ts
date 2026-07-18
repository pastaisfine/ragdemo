import type { NextRequest } from "next/server";

import { refreshAuth } from "@/lib/supabase/middleware";

export function middleware(request: NextRequest) {
  return refreshAuth(request);
}

export const config = {
  matcher: [
    "/dashboard/:path*",
    "/reports/:path*",
    "/documentation/:path*",
    "/login",
    "/set-password",
  ],
};

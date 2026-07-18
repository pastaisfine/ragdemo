import type { Metadata } from "next";

import { LoginForm } from "@/components/auth/LoginForm";
import { hasSupabaseConfig } from "@/lib/supabase/config";

export const metadata: Metadata = { title: "Dispatcher Login | MERS-AI" };
export const dynamic = "force-dynamic";

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ error?: string }>;
}) {
  const { error } = await searchParams;
  return (
    <main className="grid min-h-dvh bg-[#f1f1ed] lg:grid-cols-[0.8fr_1fr]">
      <section className="hidden flex-col justify-between bg-black p-10 text-white lg:flex">
        <p className="font-mono text-xs uppercase tracking-[0.26em]">MERS-AI / Operations</p>
        <div>
          <p className="text-7xl font-black uppercase leading-[0.85] tracking-[-0.07em]">
            Dispatch<br />Control
          </p>
          <p className="mt-7 max-w-sm text-sm leading-relaxed text-neutral-400">
            Restricted operational view for authorised simulation dispatchers.
          </p>
        </div>
        <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-neutral-500">
          Authentication required
        </p>
      </section>
      <section className="flex items-center justify-center p-5 sm:p-10">
        <div className="w-full max-w-md border border-black bg-white p-7 sm:p-10">
          <div className="flex size-12 items-center justify-center bg-red-600 text-lg font-black text-white">M</div>
          <p className="mt-8 font-mono text-[10px] uppercase tracking-[0.22em] text-neutral-500">
            Secure operations portal
          </p>
          <h1 className="mt-2 text-4xl font-black uppercase tracking-[-0.05em]">Sign in</h1>
          <LoginForm configured={hasSupabaseConfig()} roleError={error === "role"} />
        </div>
      </section>
    </main>
  );
}


import { redirect } from "next/navigation";
import { SetPasswordForm } from "@/components/auth/SetPasswordForm";
import { createClient } from "@/lib/supabase/server";

export const dynamic = "force-dynamic";

export default async function SetPasswordPage() {
  const supabase = await createClient();
  const { data: { user } } = await supabase.auth.getUser();
  if (!user) redirect("/login");

  return (
    <main className="flex min-h-dvh items-center justify-center bg-[#f1f1ed] p-5">
      <section className="w-full max-w-md border border-black bg-white p-7 sm:p-10">
        <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-neutral-500">Invitation accepted</p>
        <h1 className="mt-2 text-4xl font-black uppercase tracking-[-0.05em]">Set password</h1>
        <p className="mt-3 text-sm text-neutral-600">Create the password for your invited dispatcher account.</p>
        <SetPasswordForm />
      </section>
    </main>
  );
}

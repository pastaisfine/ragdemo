import { Layout } from "@/components/Layout";
import { hasSupabaseConfig } from "@/lib/supabase/config";
import { createClient } from "@/lib/supabase/server";
import { redirect } from "next/navigation";

export const dynamic = "force-dynamic";

export default async function PlatformLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  if (!hasSupabaseConfig()) {
    return (
      <main className="grid min-h-dvh place-items-center bg-[#f1f1ed] p-6">
        <section className="max-w-lg border border-black bg-white p-8">
          <h1 className="text-3xl font-black uppercase">Platform unavailable</h1>
          <p className="mt-4 text-sm text-neutral-600">
            Dispatcher authentication is not configured. Contact the platform administrator.
          </p>
        </section>
      </main>
    );
  }
  const supabase = await createClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();
  if (!user) redirect("/login");

  const roles = user.app_metadata?.roles;
  if (!Array.isArray(roles) || !roles.includes("dispatcher")) {
    redirect("/login?error=role");
  }

  return <Layout>{children}</Layout>;
}

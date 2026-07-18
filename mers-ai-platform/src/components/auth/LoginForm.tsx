"use client";

import { FormEvent, useState } from "react";
import { LockKeyhole } from "lucide-react";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { createClient } from "@/lib/supabase/browser";

export function LoginForm({
  configured,
  roleError = false,
}: {
  configured: boolean;
  roleError?: boolean;
}) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(
    !configured
      ? "Dispatcher authentication is not configured. Contact the platform administrator."
      : roleError
        ? "This account does not have dispatcher access."
        : null
  );
  const [submitting, setSubmitting] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!configured) return;
    setSubmitting(true);
    setError(null);
    const form = new FormData(event.currentTarget);
    try {
      const supabase = createClient();
      const { error: authError } = await supabase.auth.signInWithPassword({
        email: String(form.get("email") ?? ""),
        password: String(form.get("password") ?? ""),
      });
      if (authError) throw authError;
      router.replace("/dashboard");
      router.refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Sign in failed.");
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="mt-8 space-y-5">
      <label className="block">
        <span className="font-mono text-[10px] font-semibold uppercase tracking-[0.18em]">
          Work email
        </span>
        <Input
          required
          disabled={!configured}
          name="email"
          type="email"
          autoComplete="email"
          className="mt-2 h-12 rounded-none border-black"
        />
      </label>
      <label className="block">
        <span className="font-mono text-[10px] font-semibold uppercase tracking-[0.18em]">
          Password
        </span>
        <Input
          required
          disabled={!configured}
          name="password"
          type="password"
          autoComplete="current-password"
          className="mt-2 h-12 rounded-none border-black"
        />
      </label>
      {error && <p className="border border-red-600 bg-red-50 p-3 text-sm">{error}</p>}
      <Button
        type="submit"
        disabled={!configured || submitting}
        className="h-12 w-full rounded-none text-xs font-bold uppercase tracking-[0.16em]"
      >
        <LockKeyhole className="size-4" />
        {submitting ? "Authenticating" : "Dispatcher sign in"}
      </Button>
      <p className="text-center font-mono text-[10px] uppercase leading-relaxed tracking-[0.12em] text-neutral-500">
        Invite-only access. Contact an administrator if you need an account.
      </p>
    </form>
  );
}

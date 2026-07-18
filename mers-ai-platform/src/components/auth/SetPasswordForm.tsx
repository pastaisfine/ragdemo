"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { createClient } from "@/lib/supabase/browser";

export function SetPasswordForm() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    const form = new FormData(event.currentTarget);
    const password = String(form.get("password") ?? "");
    const confirmation = String(form.get("confirmation") ?? "");
    if (password.length < 8 || password !== confirmation) {
      setError(password.length < 8 ? "Use at least 8 characters." : "Passwords do not match.");
      setSubmitting(false);
      return;
    }
    try {
      const { error: updateError } = await createClient().auth.updateUser({ password });
      if (updateError) throw updateError;
      router.replace("/dashboard");
      router.refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Password update failed.");
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="mt-8 space-y-5">
      <Input required minLength={8} name="password" type="password" autoComplete="new-password" placeholder="NEW PASSWORD" className="h-12 rounded-none border-black" />
      <Input required minLength={8} name="confirmation" type="password" autoComplete="new-password" placeholder="CONFIRM PASSWORD" className="h-12 rounded-none border-black" />
      {error && <p className="border border-red-600 bg-red-50 p-3 text-sm">{error}</p>}
      <Button type="submit" disabled={submitting} className="h-12 w-full rounded-none text-xs font-bold uppercase tracking-[0.16em]">
        {submitting ? "Updating" : "Set password"}
      </Button>
    </form>
  );
}

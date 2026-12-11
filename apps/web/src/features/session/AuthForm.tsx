"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { Field } from "@/components/ui/Field";
import ui from "@/components/ui/ui.module.css";
import { apiRequest } from "@/lib/api/client";
import { useSession } from "./SessionProvider";

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const { refresh } = useSession();
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body: Record<string, string> = {
      email: String(form.get("email") ?? ""),
      password: String(form.get("password") ?? ""),
    };
    if (mode === "register") body.display_name = String(form.get("display_name") ?? "");
    setBusy(true);
    const r = await apiRequest("POST", `/api/v1/auth/${mode}`, { body });
    setBusy(false);
    if (!r.ok) {
      setErrors(r.error.fields);
      setMessage(r.error.message);
      return;
    }
    await refresh();
    router.push("/dashboard");
  }

  const isLogin = mode === "login";
  return (
    <main className={ui.narrow}>
      <span className={ui.badge}>Prototype-only sign-in</span>
      <h1 className={ui.h1}>{isLogin ? "Sign in" : "Create account"}</h1>
      <p className={ui.muted}>AI Sales Workforce · local prototype</p>
      <form className={`${ui.card} ${ui.form}`} onSubmit={onSubmit} noValidate>
        {message && (
          <p className={ui.alert} role="alert">
            {message}
          </p>
        )}
        {!isLogin && (
          <Field
            label="Your name"
            name="display_name"
            required
            autoComplete="name"
            error={errors.display_name}
          />
        )}
        <Field
          label="Email"
          name="email"
          type="email"
          required
          autoComplete="email"
          error={errors.email}
        />
        <Field
          label="Password"
          name="password"
          type="password"
          required
          autoComplete={isLogin ? "current-password" : "new-password"}
          hint={isLogin ? undefined : "At least 10 characters."}
          error={errors.password}
        />
        <button className={ui.button} type="submit" disabled={busy}>
          {busy ? "Please wait…" : isLogin ? "Sign in" : "Create account"}
        </button>
      </form>
      <p className={ui.muted}>
        {isLogin ? (
          <>
            No account? <Link href="/register">Create one</Link>
          </>
        ) : (
          <>
            Already registered? <Link href="/login">Sign in</Link>
          </>
        )}
      </p>
    </main>
  );
}

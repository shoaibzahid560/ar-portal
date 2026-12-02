"use client";

import { useEffect, useState, type FormEvent } from "react";
import { PasswordField } from "@/components/auth/password-field";

const fieldClass =
  "h-[44px] w-full rounded-[11px] border border-[#d9dee6] bg-white px-3.5 text-[14px] text-ink outline-none focus:border-brand focus:ring-2 focus:ring-brand/20";

/**
 * Email and password sign-in. The password comes from an administrator; a temporary one leads straight to
 * choosing a new one. "Sign in with Google" appears only when the API has Google sign-in switched on.
 */
export function PasswordSignIn() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [google, setGoogle] = useState(false);

  useEffect(() => {
    fetch("/api/auth/options", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : { google: false }))
      .then((options: { google: boolean }) => setGoogle(options.google))
      .catch(() => undefined);
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const response = await fetch("/api/auth/password/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
        cache: "no-store",
      });
      const body = (await response.json().catch(() => ({}))) as {
        detail?: unknown;
        must_change_password?: boolean;
      };
      if (!response.ok) {
        setError(
          typeof body.detail === "string"
            ? body.detail
            : "Enter your email and password.",
        );
        setPassword("");
        return;
      }
      window.location.replace(
        body.must_change_password ? "/change-password" : "/dashboard",
      );
    } catch {
      setError("The portal can’t reach its server. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <form onSubmit={(e) => void submit(e)} className="text-left" noValidate>
        <label className="mb-1.5 block text-[12px] font-bold text-[#3b4452]">
          Email
          <input
            type="email"
            name="email"
            autoComplete="username"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className={`${fieldClass} mt-1.5 font-normal`}
          />
        </label>
        <PasswordField
          label="Password"
          name="password"
          autoComplete="current-password"
          value={password}
          onChange={setPassword}
          className="mt-3 mb-1.5"
        />
        {error && (
          <p
            role="alert"
            className="mt-3 rounded-[9px] bg-[#fff0f1] px-2.5 py-2.5 text-[11px] text-danger-ink"
          >
            {error}
          </p>
        )}
        <button
          type="submit"
          disabled={busy || !email.trim() || !password}
          className="mt-4 flex h-[46px] w-full items-center justify-center rounded-[11px] bg-navy font-extrabold text-white shadow-[0_7px_18px_rgba(11,29,51,0.18)] hover:bg-navy-2 disabled:opacity-60"
        >
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
      <p className="mt-3 text-[11px] text-[#6d7583]">
        Forgot your password? Ask your administrator to reset it.
      </p>
      {google && (
        <>
          <div className="my-4 flex items-center gap-3 text-[11px] text-[#8a94a3]">
            <span className="h-px flex-1 bg-navy/10" />
            or
            <span className="h-px flex-1 bg-navy/10" />
          </div>
          <a
            href="/api/auth/google/login"
            className="flex h-[44px] w-full items-center justify-center gap-2.5 rounded-[11px] border border-[#d9dee6] bg-white font-bold text-navy hover:bg-[#f7f9fc]"
          >
            <span
              aria-hidden
              className="flex size-6 items-center justify-center rounded-full bg-navy text-[13px] font-extrabold text-white"
            >
              G
            </span>
            Sign in with Google
          </a>
        </>
      )}
    </>
  );
}

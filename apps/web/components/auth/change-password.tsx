"use client";

import { useEffect, useState, type FormEvent } from "react";
import { PasswordField } from "@/components/auth/password-field";
import { signOut } from "@/lib/auth";

type Who = { email: string; full_name: string; password_must_change: boolean };

/**
 * Choosing a new password. Required straight after signing in with a temporary password from an
 * administrator; also reachable any time from the profile menu.
 */
export function ChangePassword() {
  const [who, setWho] = useState<Who | null>(null);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    fetch("/api/auth/me", { cache: "no-store" })
      .then(async (response) => {
        if (response.status === 401) {
          window.location.replace("/login");
          return;
        }
        const me = (await response.json()) as { user: Who };
        setWho(me.user);
      })
      .catch(() =>
        setError("The portal can’t reach its server. Please try again."),
      );
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (next !== again) {
      setError("The two new passwords are different.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const response = await fetch("/api/auth/password/change", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ current_password: current, new_password: next }),
        cache: "no-store",
      });
      if (response.status === 401) {
        window.location.replace("/login");
        return;
      }
      if (!response.ok) {
        const body = (await response.json().catch(() => ({}))) as {
          detail?: unknown;
        };
        setError(
          typeof body.detail === "string"
            ? body.detail
            : "Fill in all three fields.",
        );
        return;
      }
      window.location.replace("/dashboard");
    } catch {
      setError("The portal can’t reach its server. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  const forced = who?.password_must_change ?? false;
  return (
    <form onSubmit={(e) => void submit(e)} className="text-left" noValidate>
      <p className="mb-4 text-center text-[12px] leading-relaxed text-[#6d7583]">
        {who
          ? forced
            ? `Welcome, ${who.full_name}. The password you were given is temporary: choose your own to continue.`
            : `Choose a new password for ${who.email}. You stay signed in here; other devices are signed out.`
          : "Loading…"}
      </p>
      <PasswordField
        label={forced ? "Temporary password" : "Current password"}
        autoComplete="current-password"
        value={current}
        onChange={setCurrent}
        className="mb-3"
      />
      <PasswordField
        label="New password"
        autoComplete="new-password"
        value={next}
        onChange={setNext}
        describedBy="password-rules"
        className="mb-3"
      />
      <PasswordField
        label="New password again"
        autoComplete="new-password"
        value={again}
        onChange={setAgain}
        className="mb-1"
      />
      <p id="password-rules" className="mb-1 text-[11px] text-[#6d7583]">
        At least 10 characters, and not your email address. A short sentence is
        easy to remember and hard to guess.
      </p>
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
        disabled={busy || !who || !current || !next || !again}
        className="mt-4 flex h-[46px] w-full items-center justify-center rounded-[11px] bg-navy font-extrabold text-white hover:bg-navy-2 disabled:opacity-60"
      >
        {busy ? "Saving…" : "Save new password"}
      </button>
      <p className="mt-4 text-center text-[12px]">
        {forced ? (
          <button
            type="button"
            onClick={() => void signOut()}
            className="font-bold text-brand underline"
          >
            Sign out
          </button>
        ) : (
          <a href="/dashboard" className="font-bold text-brand underline">
            Back to the portal
          </a>
        )}
      </p>
    </form>
  );
}

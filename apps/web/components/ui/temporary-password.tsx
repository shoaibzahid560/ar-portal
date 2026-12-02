"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { inputClass } from "@/components/ui/form";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";

// No look-alike characters (0/O, 1/l/I), so a password read out or written down is typed correctly.
const ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789";

/** A random temporary password such as "Kp7m-Rt4x-Wq9z" (14 characters). */
export function generatePassword(): string {
  const bytes = new Uint32Array(12);
  crypto.getRandomValues(bytes);
  const chars = Array.from(bytes, (b) => ALPHABET[b % ALPHABET.length]);
  return [0, 4, 8].map((i) => chars.slice(i, i + 4).join("")).join("-");
}

/**
 * The temporary password an administrator gives. Shown in plain text so it can be read out or copied;
 * the person replaces it at their first sign-in.
 */
export function TemporaryPasswordInput({
  value,
  onChange,
  id,
  ...rest
}: {
  value: string;
  onChange: (value: string) => void;
  id?: string;
  "aria-describedby"?: string;
}) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex gap-1.5">
      <input
        id={id}
        aria-describedby={rest["aria-describedby"]}
        className={cn(inputClass, "min-w-0 flex-1 font-mono")}
        value={value}
        autoComplete="off"
        spellCheck={false}
        onChange={(e) => {
          setCopied(false);
          onChange(e.target.value);
        }}
      />
      <Button
        type="button"
        onClick={() => {
          setCopied(false);
          onChange(generatePassword());
        }}
      >
        Generate
      </Button>
      <Button
        type="button"
        disabled={!value}
        onClick={() =>
          void navigator.clipboard
            ?.writeText(value)
            .then(() => setCopied(true))
            .catch(() => undefined)
        }
      >
        {copied ? "Copied" : "Copy"}
      </Button>
    </div>
  );
}

/** Sign-in state of an account, and a way to give it a new temporary password (which also unlocks it). */
export function ResetPassword({
  path,
  name,
  hasPassword,
  mustChange,
  locked,
  onDone,
}: {
  /** The API path that sets the password, e.g. /users/<id>/password */
  path: string;
  name: string;
  hasPassword: boolean;
  mustChange: boolean;
  locked?: boolean;
  onDone?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  const state = !hasPassword
    ? "No password yet: they can’t sign in until you give one."
    : locked
      ? "Locked after too many wrong passwords (unlocks by itself after 15 minutes)."
      : mustChange
        ? "Has a temporary password they haven’t changed yet."
        : "Signs in with their own password.";

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await api(path, { method: "POST", body: { password } });
      setDone(
        `Done. Tell ${name} the temporary password “${password}”. They’ll choose their own at the next sign-in, and were signed out everywhere.`,
      );
      setOpen(false);
      onDone?.();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rounded-[9px] border border-line px-3 py-2.5">
      <div className="flex flex-wrap items-center gap-2">
        <p className="mr-auto text-[12px]">
          <span className="font-semibold">Sign-in: </span>
          {state}
        </p>
        {!open && (
          <Button
            type="button"
            onClick={() => {
              setDone(null);
              setPassword(generatePassword());
              setOpen(true);
            }}
          >
            {hasPassword ? "Reset password…" : "Give a password…"}
          </Button>
        )}
      </div>
      {open && (
        <div className="mt-2.5">
          <TemporaryPasswordInput value={password} onChange={setPassword} />
          <p className="mt-1 text-[11px] text-muted">
            A temporary password: they must choose their own at the next
            sign-in. It also unlocks the account.
          </p>
          <div className="mt-2 flex justify-end gap-2">
            <Button
              type="button"
              onClick={() => setOpen(false)}
              disabled={busy}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="primary"
              disabled={busy || password.trim().length < 10}
              onClick={() => void save()}
            >
              {busy ? "Saving…" : "Set temporary password"}
            </Button>
          </div>
        </div>
      )}
      {error && <p className="mt-2 text-[12px] text-danger-ink">{error}</p>}
      {done && (
        <p role="status" className="mt-2 text-[12px] text-ok-ink">
          {done}
        </p>
      )}
    </div>
  );
}

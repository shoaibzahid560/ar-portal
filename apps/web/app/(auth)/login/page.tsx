import type { Metadata } from "next";
import { Suspense } from "react";
import { AuthCard } from "@/components/auth/auth-card";
import { PasswordSignIn } from "@/components/auth/password-sign-in";

export const metadata: Metadata = { title: "Sign in" };

/** Messages for /login?error=<code>. The codes come from the API's sign-in routes. */
const MESSAGES: Record<string, { text: string; kind: "error" | "info" }> = {
  not_registered: {
    kind: "error",
    text: "This Google account isn’t registered for the portal, or it has been deactivated. Ask your administrator to add you.",
  },
  domain: {
    kind: "error",
    text: "Please sign in with your company Google account.",
  },
  state: {
    kind: "error",
    text: "The sign-in took too long or was interrupted. Please try again.",
  },
  google: {
    kind: "error",
    text: "Google didn’t complete the sign-in. Please try again.",
  },
  google_off: {
    kind: "info",
    text: "Google sign-in is switched off. Sign in with your email and password.",
  },
  signed_out: { kind: "info", text: "You’ve been signed out." },
};

export default function LoginPage({ searchParams }: PageProps<"/login">) {
  return (
    <AuthCard subtitle="Sign in with the email and password your administrator gave you.">
      <PasswordSignIn />

      <Suspense>
        {searchParams.then((params) => {
          const code = typeof params.error === "string" ? params.error : "";
          const message = MESSAGES[code];
          if (!message) return null;
          return (
            <p
              role={message.kind === "error" ? "alert" : "status"}
              className={
                message.kind === "error"
                  ? "mt-3 rounded-[9px] bg-[#fff0f1] px-2.5 py-2.5 text-left text-[11px] text-danger-ink"
                  : "mt-3 rounded-[9px] bg-[#edf9f2] px-2.5 py-2.5 text-left text-[11px] text-ok-ink"
              }
            >
              {message.text}
            </p>
          );
        })}
      </Suspense>
    </AuthCard>
  );
}

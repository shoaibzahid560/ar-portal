import type { ReactNode } from "react";
import { APP_MONOGRAM, APP_NAME } from "@/lib/config";

/** The sign-in pages' card: the portal's mark and name over a soft background. */
export function AuthCard({
  subtitle,
  children,
}: {
  subtitle: string;
  children: ReactNode;
}) {
  return (
    <main className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[linear-gradient(115deg,#ffd8b7_0%,#f8e3e4_42%,#eaf2ff_100%)] p-4">
      <div
        aria-hidden
        className="pointer-events-none absolute -top-[150px] -left-[130px] size-[420px] rounded-full bg-[#fff4e9] opacity-30"
      />
      <div
        aria-hidden
        className="pointer-events-none absolute -right-[190px] -bottom-[220px] size-[520px] rounded-full bg-[#dcecff] opacity-30"
      />

      <div className="relative w-full max-w-[430px] rounded-[22px] border border-white/90 bg-white/85 px-8 pt-9 pb-8 text-center shadow-[0_28px_80px_rgba(21,35,55,0.16)] backdrop-blur-lg max-[480px]:px-5">
        <div className="mx-auto mb-4 flex size-[72px] items-center justify-center rounded-2xl bg-navy text-[24px] font-extrabold text-white shadow-[0_8px_24px_rgba(11,29,51,0.16)]">
          {APP_MONOGRAM}
        </div>
        <h1 className="text-[26px] font-extrabold tracking-[-0.6px] text-navy">
          {APP_NAME}
        </h1>
        <p className="mt-2 mb-6 text-[12px] leading-relaxed text-[#6d7583]">
          {subtitle}
        </p>

        {children}

        <p className="mt-5 border-t border-navy/10 pt-4 text-[10px] leading-relaxed text-[#7a818c]">
          Access is limited to registered accounts. Every sign-in is recorded.
        </p>
      </div>
    </main>
  );
}

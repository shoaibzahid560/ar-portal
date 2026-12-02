"use client";

import { Eye, EyeOff } from "lucide-react";
import { useId, useState } from "react";

const fieldClass =
  "h-[44px] w-full rounded-[11px] border border-[#d9dee6] bg-white pr-11 pl-3.5 text-[14px] font-normal text-ink outline-none focus:border-brand focus:ring-2 focus:ring-brand/20";

/**
 * A labelled password box with an eye button to show or hide what was typed, so a long password can be
 * checked before it is sent.
 */
export function PasswordField({
  label,
  value,
  onChange,
  autoComplete,
  name,
  describedBy,
  className,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  autoComplete: "current-password" | "new-password";
  name?: string;
  describedBy?: string;
  className?: string;
}) {
  const id = useId();
  const [visible, setVisible] = useState(false);
  return (
    <div className={className}>
      <label
        htmlFor={id}
        className="block text-[12px] font-bold text-[#3b4452]"
      >
        {label}
      </label>
      <div className="relative mt-1.5">
        <input
          id={id}
          name={name}
          type={visible ? "text" : "password"}
          autoComplete={autoComplete}
          autoCapitalize="off"
          autoCorrect="off"
          spellCheck={false}
          value={value}
          aria-describedby={describedBy}
          onChange={(e) => onChange(e.target.value)}
          className={fieldClass}
        />
        <button
          type="button"
          onClick={() => setVisible((v) => !v)}
          aria-label={
            visible
              ? `Hide ${label.toLowerCase()}`
              : `Show ${label.toLowerCase()}`
          }
          aria-pressed={visible}
          title={visible ? "Hide" : "Show"}
          className="absolute top-1/2 right-1.5 flex size-8 -translate-y-1/2 items-center justify-center rounded-[8px] text-[#6d7583] hover:bg-[#f0f2f6] hover:text-navy focus-visible:outline-2 focus-visible:outline-brand"
        >
          {visible ? (
            <EyeOff size={18} aria-hidden />
          ) : (
            <Eye size={18} aria-hidden />
          )}
        </button>
      </div>
    </div>
  );
}

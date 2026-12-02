import type { Metadata } from "next";
import { AuthCard } from "@/components/auth/auth-card";
import { ChangePassword } from "@/components/auth/change-password";

export const metadata: Metadata = { title: "Change password" };

export default function ChangePasswordPage() {
  return (
    <AuthCard subtitle="Change your password">
      <ChangePassword />
    </AuthCard>
  );
}

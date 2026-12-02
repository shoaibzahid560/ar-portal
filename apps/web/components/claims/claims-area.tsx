"use client";

import { useSearchParams } from "next/navigation";
import { ClaimsTable } from "@/components/claims/claims-table";
import { DeletedClaims } from "@/components/claims/deleted-claims";

/** The Claims screen: the claims list, or Deleted Claims when that view is chosen. */
export function ClaimsArea() {
  const view = useSearchParams().get("view");
  return view === "deleted" ? (
    <DeletedClaims />
  ) : (
    <ClaimsTable moduleKey="claims" />
  );
}

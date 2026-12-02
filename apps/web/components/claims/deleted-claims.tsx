"use client";

import Link from "next/link";
import { useState } from "react";
import { EmptyState } from "@/components/data/empty-state";
import { Panel } from "@/components/data/panel";
import { StatusPill } from "@/components/data/status-pill";
import { Table, Td, Th } from "@/components/data/table";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, FormError, inputClass } from "@/components/ui/form";
import { api, type DeletedBatch, type DeletedClaim } from "@/lib/api";
import { formatDate, formatDateTime, formatMoney } from "@/lib/format";
import { useApi } from "@/lib/use-api";

const CONFIRM_WORD = "DELETE";

/**
 * Deleted Claims: uploads whose claims were moved out of the portal. Each can be restored exactly as it was,
 * or (Portal Owner only) deleted permanently with its notes and files.
 */
export function DeletedClaims() {
  const batches = useApi<DeletedBatch[]>("/uploads/deleted");
  const [asking, setAsking] = useState<{
    batch: DeletedBatch;
    kind: "restore" | "purge";
  } | null>(null);
  const [done, setDone] = useState<string | null>(null);

  if (batches.error)
    return (
      <EmptyState
        title="Deleted Claims could not be loaded"
        description={batches.error}
      />
    );
  if (!batches.data) return <p className="text-muted">Loading…</p>;

  return (
    <>
      <h2 className="mb-1 text-[16px] font-bold">Deleted Claims</h2>
      <p className="mb-3 text-[12px] text-muted">
        Claims here are out of every list, count, report and reminder. Restore
        brings an upload’s claims back exactly as they were, with their notes
        and work. Deleting permanently removes the upload and its claims from
        the database for good.
      </p>
      {done && (
        <p
          role="status"
          className="mb-3 rounded-[9px] bg-ok-soft px-3 py-2.5 text-[12px] text-ok-ink"
        >
          {done}
        </p>
      )}
      {batches.data.length === 0 ? (
        <Panel>
          <EmptyState
            title="Deleted Claims is empty"
            description="To delete a committed upload's claims, open the upload and choose Delete upload."
          />
        </Panel>
      ) : (
        <div className="flex flex-col gap-3">
          {batches.data.map((batch) => (
            <BatchCard
              key={batch.upload.id}
              batch={batch}
              onAsk={(kind) => {
                setDone(null);
                setAsking({ batch, kind });
              }}
            />
          ))}
        </div>
      )}
      {asking && (
        <ConfirmDialog
          batch={asking.batch}
          kind={asking.kind}
          onClose={() => setAsking(null)}
          onDone={(message) => {
            setAsking(null);
            setDone(message);
            batches.reload();
          }}
        />
      )}
    </>
  );
}

function BatchCard({
  batch,
  onAsk,
}: {
  batch: DeletedBatch;
  onAsk: (kind: "restore" | "purge") => void;
}) {
  const [open, setOpen] = useState(false);
  const u = batch.upload;
  return (
    <Panel flush>
      <div className="flex flex-wrap items-center gap-2 px-[15px] pt-[13px]">
        <Link
          href={`/uploads/${u.id}`}
          className="text-[14px] font-bold hover:underline"
        >
          {u.number}
        </Link>
        <StatusPill
          label={`${batch.claim_count} claim${batch.claim_count === 1 ? "" : "s"}`}
          tone="danger"
        />
        {batch.worked_count > 0 && (
          <StatusPill label={`${batch.worked_count} worked`} tone="warn" />
        )}
        <span className="text-[12px] text-muted">
          {u.practice.name} · {u.file_name}
        </span>
        <span className="ml-auto flex flex-wrap gap-2">
          <Button onClick={() => setOpen((v) => !v)} aria-expanded={open}>
            {open ? "Hide claims" : "Show claims"}
          </Button>
          {batch.can_restore && (
            <Button variant="primary" onClick={() => onAsk("restore")}>
              Restore
            </Button>
          )}
          {batch.can_purge && (
            <Button className="text-danger-ink" onClick={() => onAsk("purge")}>
              Delete permanently…
            </Button>
          )}
        </span>
      </div>
      <p className="px-[15px] pt-1.5 pb-[13px] text-[11px] text-muted">
        Uploaded by {u.uploaded_by.name} on {formatDateTime(u.created_at)} ·
        Deleted by {u.deleted_by?.name ?? "—"} on {formatDateTime(u.deleted_at)}
        {u.delete_reason ? `: ${u.delete_reason}` : ""}
      </p>
      {open && <ClaimsOf uploadId={u.id} total={batch.claim_count} />}
    </Panel>
  );
}

function ClaimsOf({ uploadId, total }: { uploadId: string; total: number }) {
  const claims = useApi<DeletedClaim[]>(`/uploads/${uploadId}/deleted-claims`);
  if (claims.error)
    return <p className="px-[15px] pb-3 text-danger-ink">{claims.error}</p>;
  if (!claims.data)
    return <p className="px-[15px] pb-3 text-muted">Loading claims…</p>;
  return (
    <div className="border-t border-line">
      <Table>
        <thead>
          <tr>
            <Th className="pl-[15px]">Claim</Th>
            <Th>Patient</Th>
            <Th>Service date</Th>
            <Th>Insurance carrier</Th>
            <Th className="text-right">Billed</Th>
            <Th>Claim status</Th>
            <Th>Worked</Th>
          </tr>
        </thead>
        <tbody>
          {claims.data.map((c) => (
            <tr key={c.id}>
              <Td className="pl-[15px] font-semibold">{c.number}</Td>
              <Td>{c.patient_name}</Td>
              <Td>{formatDate(c.service_date)}</Td>
              <Td>{c.insurance_carrier}</Td>
              <Td className="text-right tabular-nums">
                {formatMoney(c.billed)}
              </Td>
              <Td>{c.claim_status ?? "—"}</Td>
              <Td>
                {c.worked ? <StatusPill label="Worked" tone="warn" /> : "—"}
              </Td>
            </tr>
          ))}
        </tbody>
      </Table>
      {claims.data.length < total && (
        <p className="px-[15px] py-2 text-[11px] text-muted">
          Showing the first {claims.data.length} of {total} claims.
        </p>
      )}
    </div>
  );
}

function ConfirmDialog({
  batch,
  kind,
  onClose,
  onDone,
}: {
  batch: DeletedBatch;
  kind: "restore" | "purge";
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const u = batch.upload;
  const count = `${batch.claim_count} claim${batch.claim_count === 1 ? "" : "s"}`;
  const purge = kind === "purge";

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      await api(`/uploads/${u.id}/${purge ? "purge" : "restore"}`, {
        method: "POST",
        body: {},
      });
      onDone(
        purge
          ? `${u.number} and its ${count} were deleted permanently.`
          : `${count} of ${u.number} are back in the Claims list.`,
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      title={purge ? `Delete ${u.number} permanently` : `Restore ${u.number}`}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button
            variant="primary"
            className={
              purge ? "border-danger bg-danger hover:bg-danger-ink" : undefined
            }
            disabled={busy || (purge && typed.trim() !== CONFIRM_WORD)}
            onClick={() => void confirm()}
          >
            {busy
              ? "Working…"
              : purge
                ? "Delete permanently"
                : `Restore ${count}`}
          </Button>
        </>
      }
    >
      {purge ? (
        <>
          <p className="mb-2 text-[12px]">
            This removes {u.number} completely: its {count} with their notes and
            EOB files, its lines and its original file. It won’t appear anywhere
            in the portal.
            {batch.worked_count > 0 &&
              ` ${batch.worked_count} of the claims have recorded work, which goes too.`}{" "}
            <strong>This can’t be undone.</strong>
          </p>
          <p className="mb-3 text-[12px] text-muted">
            Only the audit log keeps a note of which upload and file it was, and
            who deleted it.
          </p>
          <Field label={`Type ${CONFIRM_WORD} to confirm`}>
            <input
              className={inputClass}
              value={typed}
              autoComplete="off"
              onChange={(e) => setTyped(e.target.value)}
            />
          </Field>
        </>
      ) : (
        <p className="mb-3 text-[12px]">
          {count} of {u.number} go back to every list, count and report, with
          their notes, work and assignments exactly as they were.
        </p>
      )}
      <FormError message={error} />
    </Dialog>
  );
}

"""
Deleted Claims. A committed upload's claims can be moved to Deleted Claims as one batch, restored from
there, or deleted permanently.

- Move to Deleted Claims (claims.delete: Portal Owner and Organization Admin by default). Every claim the
  upload created leaves every list, count, dashboard, report and reminder. Nothing is lost yet: notes, work
  columns, assignments and EOB files are kept. Lines a reviewer merged into one of these claims go with it.
  Claims the upload only updated (they came from earlier uploads) keep their current values. The lines are
  freed, so a corrected sheet can be uploaded again.
- Restore (claims.delete). Everything comes back exactly as it was, unless some of the same lines were
  uploaded again in the meantime: restoring then would create duplicates, so it is refused and the claims
  are named.
- Delete permanently (claims.purge: Portal Owner only). Everything goes, from the database and from storage:
  the upload itself, its claims, their notes and EOB files, its lines and its original file. It no longer
  appears anywhere in the portal. This cannot be undone. Only the audit log keeps a record (which upload and
  file, how many claims, who deleted it and why), as it never holds patient details and can't be changed.
"""

import logging
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select, update

from app.core import audit
from app.core.context import Ctx
from app.core.storage import get_storage
from app.modules.claims.models import Claim, ClaimNote, ClaimPrint
from app.modules.claims.schemas import claim_label
from app.modules.notifications import service as notify
from app.modules.notifications.models import Notification
from app.modules.uploads.models import Upload, UploadRow
from app.modules.uploads.schemas import DeletedBatch, DeletedClaim, PurgeResult, UploadDetail, upload_label
from app.modules.uploads.service import WORK_FIELDS, detail, load_visible, to_out

logger = logging.getLogger(__name__)

DELETED_LIST = "/claims?view=deleted"
SHOWN_CLAIMS = 1000  # claims listed per deleted upload; the count always covers all of them


def _now() -> datetime:
    return datetime.now(UTC)


def _require(ctx: Ctx, permission: str, upload: Upload) -> None:
    if not ctx.access.has(permission, upload.practice_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Permission required in this practice: {permission}")


def _require_status(upload: Upload, wanted: str, doing: str) -> None:
    if upload.status != wanted:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"This upload is {upload.status}; it can't be {doing} now."
        )


async def _batch(ctx: Ctx, upload: Upload, *, deleted: bool) -> list[Claim]:
    """The claims that move together: those the upload created, then lines merged into them."""
    state = Claim.deleted_at.is_not(None) if deleted else Claim.deleted_at.is_(None)
    own = list(
        await ctx.db.scalars(
            select(Claim)
            .where(Claim.upload_id == upload.id, Claim.withdrawn_at.is_(None), state)
            .order_by(Claim.number)
        )
    )
    ids = [c.id for c in own]
    if not ids:
        return own
    merged = await ctx.db.scalars(
        select(Claim)
        .where(Claim.merged_into_id.in_(ids), Claim.upload_id != upload.id, state)
        .order_by(Claim.number)
    )
    return own + list(merged)


async def _worked(ctx: Ctx, claims: list[Claim]) -> set[uuid.UUID]:
    """Claims with notes, work columns or a lifecycle step recorded on them."""
    if not claims:
        return set()
    noted = set(
        await ctx.db.scalars(
            select(ClaimNote.claim_id).where(ClaimNote.claim_id.in_([c.id for c in claims])).distinct()
        )
    )
    return {
        c.id
        for c in claims
        if c.id in noted or c.work_state != "open" or any(getattr(c, f) is not None for f in WORK_FIELDS)
    }


# ---- Move to Deleted Claims --------------------------------------------------------------------------------


async def delete_upload(ctx: Ctx, upload_id: uuid.UUID, reason: str | None) -> UploadDetail:
    upload = await load_visible(ctx, upload_id)
    _require(ctx, "claims.delete", upload)
    _require_status(upload, "committed", "deleted")
    if not reason or len(reason.strip()) < 5:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Give a reason for deleting this upload's claims.")
    reason = reason.strip()

    claims = await _batch(ctx, upload, deleted=False)
    worked = await _worked(ctx, claims)
    now = _now()
    label = upload_label(upload.number)
    for claim in claims:
        claim.deleted_fingerprint = claim.fingerprint
        claim.fingerprint = f"deleted:{claim.id}"  # frees the line, so it can be uploaded again
        claim.deleted_at, claim.deleted_by = now, ctx.user.id
        audit.record(
            ctx.db,
            action="claim.deleted",
            entity_type="claim",
            entity_id=claim.id,
            actor_user_id=ctx.user.id,
            practice_id=claim.practice_id,
            after={"claim": claim_label(claim.number), "upload": label, "reason": reason},
        )
    if claims:
        prints = await ctx.db.scalars(
            select(ClaimPrint).where(
                ClaimPrint.claim_id.in_([c.id for c in claims]), ClaimPrint.deleted_fingerprint.is_(None)
            )
        )
        for line in prints:
            line.deleted_fingerprint, line.fingerprint = line.fingerprint, f"deleted:{line.id}"

    upload.status, upload.deleted_by, upload.deleted_at, upload.delete_reason = (
        "deleted",
        ctx.user.id,
        now,
        reason,
    )
    live = [c for c in claims if c.merged_into_id is None]
    audit.record(
        ctx.db,
        action="upload.deleted",
        entity_type="upload",
        entity_id=upload.id,
        actor_user_id=ctx.user.id,
        practice_id=upload.practice_id,
        after={
            "deleted_claims": len(live),
            "merged_lines": len(claims) - len(live),
            "worked_claims": len(worked),
            "reason": reason,
        },
    )
    notify.send(
        ctx.db,
        await notify.oversight(ctx.db) | {upload.uploaded_by},
        kind="upload.deleted",
        title=f"{ctx.user.full_name} moved {len(live)} claim(s) of {label} to Deleted Claims",
        body=reason,
        link=f"/uploads/{upload.id}",
        actor=ctx.user.id,
    )
    await ctx.db.commit()
    await ctx.db.refresh(upload)
    return await detail(ctx, upload)


# ---- Restore -----------------------------------------------------------------------------------------------


async def restore_upload(ctx: Ctx, upload_id: uuid.UUID) -> UploadDetail:
    upload = await load_visible(ctx, upload_id)
    _require(ctx, "claims.delete", upload)
    _require_status(upload, "deleted", "restored")

    claims = await _batch(ctx, upload, deleted=True)
    ids = {c.id for c in claims}
    # A line of this upload merged into a claim of another deleted upload comes back with that upload instead.
    elsewhere = {c.merged_into_id for c in claims if c.merged_into_id and c.merged_into_id not in ids}
    if elsewhere:
        still_deleted = set(
            await ctx.db.scalars(
                select(Claim.id).where(Claim.id.in_(elsewhere), Claim.deleted_at.is_not(None))
            )
        )
        claims = [c for c in claims if c.merged_into_id not in still_deleted]
        ids = {c.id for c in claims}
    prints = (
        list(
            await ctx.db.scalars(
                select(ClaimPrint).where(
                    ClaimPrint.claim_id.in_(ids), ClaimPrint.deleted_fingerprint.is_not(None)
                )
            )
        )
        if ids
        else []
    )

    # Restoring must not bring back a line that was uploaded again meanwhile.
    wanted = {c.deleted_fingerprint for c in claims if c.deleted_fingerprint} | {
        p.deleted_fingerprint for p in prints if p.deleted_fingerprint
    }
    if wanted:
        holders = set(
            await ctx.db.scalars(
                select(Claim.number).where(
                    Claim.practice_id == upload.practice_id, Claim.fingerprint.in_(wanted)
                )
            )
        ) | set(
            await ctx.db.scalars(
                select(Claim.number)
                .join(ClaimPrint, ClaimPrint.claim_id == Claim.id)
                .where(ClaimPrint.practice_id == upload.practice_id, ClaimPrint.fingerprint.in_(wanted))
            )
        )
        if holders:
            numbers = sorted(holders)
            shown = ", ".join(claim_label(n) for n in numbers[:10])
            more = f" and {len(numbers) - 10} more" if len(numbers) > 10 else ""
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Some lines of this upload were uploaded again after it was deleted, and are now claim(s) "
                f"{shown}{more}. Restoring would create duplicates. Leave it in Deleted Claims, or delete it "
                "permanently.",
            )

    label = upload_label(upload.number)
    for claim in claims:
        claim.fingerprint = claim.deleted_fingerprint or claim.fingerprint
        claim.deleted_fingerprint, claim.deleted_at, claim.deleted_by = None, None, None
        audit.record(
            ctx.db,
            action="claim.restored",
            entity_type="claim",
            entity_id=claim.id,
            actor_user_id=ctx.user.id,
            practice_id=claim.practice_id,
            after={"claim": claim_label(claim.number), "upload": label},
        )
    for line in prints:
        line.fingerprint, line.deleted_fingerprint = line.deleted_fingerprint or line.fingerprint, None

    upload.status, upload.deleted_by, upload.deleted_at, upload.delete_reason = "committed", None, None, None
    live = [c for c in claims if c.merged_into_id is None]
    audit.record(
        ctx.db,
        action="upload.restored",
        entity_type="upload",
        entity_id=upload.id,
        actor_user_id=ctx.user.id,
        practice_id=upload.practice_id,
        after={"restored_claims": len(live), "merged_lines": len(claims) - len(live)},
    )
    notify.send(
        ctx.db,
        await notify.oversight(ctx.db) | {upload.uploaded_by},
        kind="upload.restored",
        title=f"{ctx.user.full_name} restored {len(live)} claim(s) of {label} from Deleted Claims",
        link=f"/uploads/{upload.id}",
        actor=ctx.user.id,
    )
    await ctx.db.commit()
    await ctx.db.refresh(upload)
    return await detail(ctx, upload)


# ---- Delete permanently ------------------------------------------------------------------------------------


async def purge_upload(ctx: Ctx, upload_id: uuid.UUID) -> PurgeResult:
    upload = await load_visible(ctx, upload_id)
    _require(ctx, "claims.purge", upload)
    _require_status(upload, "deleted", "deleted permanently")

    claims = await _batch(ctx, upload, deleted=True)
    ids = {c.id for c in claims}
    # Every claim that names this upload must go with it. A line merged elsewhere and restored with another
    # upload is only a hidden line, so it goes; a claim in use would never be removed silently.
    others = [
        c for c in await ctx.db.scalars(select(Claim).where(Claim.upload_id == upload.id)) if c.id not in ids
    ]
    in_use = [
        c for c in others if c.merged_into_id is None and c.deleted_at is None and c.withdrawn_at is None
    ]
    if in_use:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{len(in_use)} claim(s) of this upload are in use ({claim_label(in_use[0].number)}), so it "
            "can't be deleted permanently.",
        )
    claims += others
    ids |= {c.id for c in others}
    # Anything still merged into these claims goes too: the merge points at a claim that will be gone.
    while ids:
        more = list(
            await ctx.db.scalars(select(Claim).where(Claim.merged_into_id.in_(ids), Claim.id.not_in(ids)))
        )
        if not more:
            break
        claims += more
        ids |= {c.id for c in more}

    files = [c.eob_storage_key for c in claims if c.eob_storage_key]
    if upload.storage_key:
        files.append(upload.storage_key)
    numbers = sorted(claim_label(c.number) for c in claims if c.merged_into_id is None)
    if ids:
        # Other uploads' lines may name these claims (which claim a line updated or became): forget that.
        await ctx.db.execute(
            update(UploadRow).where(UploadRow.target_claim_id.in_(ids)).values(target_claim_id=None)
        )
        await ctx.db.execute(
            update(UploadRow).where(UploadRow.result_claim_id.in_(ids)).values(result_claim_id=None)
        )
        await ctx.db.execute(update(Claim).where(Claim.merged_into_id.in_(ids)).values(merged_into_id=None))
        links = [f"/claims/{i}" for i in ids] + [f"/review/{i}" for i in ids]
        await ctx.db.execute(delete(Notification).where(Notification.link.in_(links)))
        # Notes and line prints go with their claims (ON DELETE CASCADE).
        await ctx.db.execute(delete(Claim).where(Claim.id.in_(ids)))
    # Lines of other sheets this upload attached to older claims (as updates) point at it: they go too, so a
    # later sheet with such a line asks for a decision again.
    await ctx.db.execute(delete(ClaimPrint).where(ClaimPrint.upload_id == upload.id))
    await ctx.db.execute(delete(Notification).where(Notification.link == f"/uploads/{upload.id}"))
    label = upload_label(upload.number)
    audit.record(
        ctx.db,
        action="upload.purged",
        entity_type="upload",
        entity_id=upload.id,
        actor_user_id=ctx.user.id,
        practice_id=upload.practice_id,
        after={
            # The upload itself is removed, so its label and file name are kept here, for the audit log.
            "upload": label,
            "file_name": upload.file_name,
            "uploaded_at": upload.created_at.isoformat(),
            "delete_reason": upload.delete_reason,
            "purged_claims": len(numbers),
            "merged_lines": len(ids) - len(numbers),
            "files_removed": len(files),
            "claims": numbers,
        },
    )
    notify.send(
        ctx.db,
        await notify.oversight(ctx.db) | {upload.uploaded_by},
        kind="upload.purged",
        title=f"{ctx.user.full_name} permanently deleted {label} and its {len(numbers)} claim(s)",
        body=upload.file_name,
        link="/audit",
        actor=ctx.user.id,
    )
    # Its lines and row errors go with it (ON DELETE CASCADE).
    await ctx.db.delete(upload)
    await ctx.db.commit()

    # Files go after the database change is saved, so a failed commit never leaves claims without their files.
    storage = get_storage()
    for key in files:
        try:
            storage.delete(key)
        except Exception as error:  # noqa: BLE001
            logger.warning("Could not remove a stored file of %s: %s", label, type(error).__name__)
    return PurgeResult(upload=label, purged_claims=len(numbers))


# ---- The Deleted Claims list -------------------------------------------------------------------------------


def _deleted_uploads(ctx: Ctx):  # type: ignore[no-untyped-def]
    statement = select(Upload).where(Upload.status == "deleted")
    practices = ctx.access.practices_with("claims.delete")
    if practices is not None:
        statement = statement.where(Upload.practice_id.in_(practices))
    return statement


async def deleted_batches(ctx: Ctx) -> list[DeletedBatch]:
    """Every upload in Deleted Claims, newest first, with how many claims each holds."""
    uploads = list(await ctx.db.scalars(_deleted_uploads(ctx).order_by(Upload.deleted_at.desc())))
    outs = await to_out(ctx, uploads)
    batches = []
    for upload, out in zip(uploads, outs, strict=True):
        claims = await _batch(ctx, upload, deleted=True)
        live = [c for c in claims if c.merged_into_id is None]
        worked = await _worked(ctx, live)
        batches.append(
            DeletedBatch(
                upload=out,
                claim_count=len(live),
                worked_count=len(worked),
                can_restore=ctx.access.has("claims.delete", upload.practice_id),
                can_purge=ctx.access.has("claims.purge", upload.practice_id),
            )
        )
    return batches


async def deleted_claims(ctx: Ctx, upload_id: uuid.UUID) -> list[DeletedClaim]:
    """The claims of one deleted upload (the first SHOWN_CLAIMS), to check before restoring or deleting."""
    upload = await ctx.db.scalar(_deleted_uploads(ctx).where(Upload.id == upload_id))
    if upload is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This upload isn't in Deleted Claims.")
    claims = [c for c in await _batch(ctx, upload, deleted=True) if c.merged_into_id is None]
    worked = await _worked(ctx, claims)
    return [
        DeletedClaim(
            id=c.id,
            number=claim_label(c.number),
            patient_name=c.patient_name,
            service_date=c.service_date,
            insurance_carrier=c.insurance_carrier,
            billed=c.billed,
            claim_status=c.claim_status,
            worked=c.id in worked,
        )
        for c in claims[:SHOWN_CLAIMS]
    ]


async def deleted_count(ctx: Ctx) -> int | None:
    """Claims in Deleted Claims that this person may restore. None when they can't use Deleted Claims."""
    practices = ctx.access.practices_with("claims.delete")
    if practices is not None and not practices:
        return None
    statement = (
        select(func.count())
        .select_from(Claim)
        .join(Upload, Upload.id == Claim.upload_id)
        .where(Claim.deleted_at.is_not(None), Claim.merged_into_id.is_(None), Upload.status == "deleted")
    )
    if practices is not None:
        statement = statement.where(Claim.practice_id.in_(practices))
    return await ctx.db.scalar(statement) or 0

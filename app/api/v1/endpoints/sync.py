from datetime import date, timedelta

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.deps import CurrentUser
from app.models.sync_log import SyncType
from app.models.user import UserRole
from app.services.sam_gov_sync import run_sync

router = APIRouter()


class SyncRequest(BaseModel):
    posted_from: date | None = None
    posted_to: date | None = None
    ptype: str = "p,r"


class SyncResponse(BaseModel):
    id: str
    status: str
    records_fetched: int
    records_created: int
    records_updated: int
    records_skipped: int
    error_message: str | None

    model_config = {"from_attributes": True}


@router.post("/trigger", response_model=SyncResponse)
async def trigger_sync(
    user: CurrentUser,
    payload: SyncRequest | None = None,
) -> SyncResponse:
    """Manually trigger a SAM.gov sync. Admin only."""
    if user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin access required.")

    body = payload or SyncRequest()

    sync_log = await run_sync(
        posted_from=body.posted_from,
        posted_to=body.posted_to,
        ptype=body.ptype,
        sync_type=SyncType.MANUAL,
    )

    return SyncResponse(
        id=str(sync_log.id),
        status=sync_log.status.value,
        records_fetched=sync_log.records_fetched,
        records_created=sync_log.records_created,
        records_updated=sync_log.records_updated,
        records_skipped=sync_log.records_skipped,
        error_message=sync_log.error_message,
    )

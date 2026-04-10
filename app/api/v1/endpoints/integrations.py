from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.api.deps import CurrentUser, DBSession
from app.models.crm import CrmExportLog, CrmIntegration, CrmProvider
from app.models.opportunity import Opportunity
from app.services.hubspot import (
    HubSpotError,
    ensure_custom_properties,
    push_opportunity_as_deal,
    verify_token,
)

router = APIRouter()


# ── Connection Management ──

class ConnectRequest(BaseModel):
    access_token: str


class IntegrationResponse(BaseModel):
    id: str
    provider: str
    is_active: bool
    last_synced_at: str | None
    created_at: str

    model_config = {"from_attributes": True}


@router.post("/hubspot/connect", response_model=IntegrationResponse)
async def connect_hubspot(
    payload: ConnectRequest,
    user: CurrentUser,
    db: DBSession,
) -> IntegrationResponse:
    """Connect HubSpot using a Private App token."""
    # Verify the token works
    try:
        await verify_token(payload.access_token)
    except HubSpotError as e:
        raise HTTPException(status_code=400, detail=f"Invalid HubSpot token: {e.message}")

    # Upsert integration record
    result = await db.execute(
        select(CrmIntegration).where(
            CrmIntegration.user_id == user.id,
            CrmIntegration.provider == CrmProvider.HUBSPOT,
        )
    )
    integration = result.scalar_one_or_none()

    if integration:
        integration.access_token = payload.access_token
        integration.is_active = True
    else:
        integration = CrmIntegration(
            user_id=user.id,
            provider=CrmProvider.HUBSPOT,
            access_token=payload.access_token,
            is_active=True,
        )
        db.add(integration)

    await db.commit()
    await db.refresh(integration)

    return IntegrationResponse(
        id=str(integration.id),
        provider=integration.provider.value,
        is_active=integration.is_active,
        last_synced_at=integration.last_synced_at.isoformat() if integration.last_synced_at else None,
        created_at=integration.created_at.isoformat(),
    )


@router.get("/hubspot/status")
async def hubspot_status(user: CurrentUser, db: DBSession) -> dict:
    """Check if HubSpot is connected."""
    result = await db.execute(
        select(CrmIntegration).where(
            CrmIntegration.user_id == user.id,
            CrmIntegration.provider == CrmProvider.HUBSPOT,
        )
    )
    integration = result.scalar_one_or_none()

    if integration and integration.is_active:
        return {
            "connected": True,
            "id": str(integration.id),
            "last_synced_at": integration.last_synced_at.isoformat() if integration.last_synced_at else None,
        }

    return {"connected": False}


@router.post("/hubspot/disconnect")
async def disconnect_hubspot(user: CurrentUser, db: DBSession) -> dict[str, str]:
    """Disconnect HubSpot integration."""
    result = await db.execute(
        select(CrmIntegration).where(
            CrmIntegration.user_id == user.id,
            CrmIntegration.provider == CrmProvider.HUBSPOT,
        )
    )
    integration = result.scalar_one_or_none()

    if integration:
        integration.is_active = False
        await db.commit()

    return {"detail": "HubSpot disconnected."}


# ── Push to CRM ──

@router.post("/hubspot/push/{opportunity_id}")
async def push_to_hubspot(
    opportunity_id: UUID,
    user: CurrentUser,
    db: DBSession,
) -> dict:
    """Push an opportunity to HubSpot as a Deal."""
    # Get active integration
    result = await db.execute(
        select(CrmIntegration).where(
            CrmIntegration.user_id == user.id,
            CrmIntegration.provider == CrmProvider.HUBSPOT,
            CrmIntegration.is_active.is_(True),
        )
    )
    integration = result.scalar_one_or_none()

    if integration is None:
        raise HTTPException(status_code=400, detail="HubSpot is not connected. Go to Settings → Integrations.")

    # Get opportunity
    opp_result = await db.execute(
        select(Opportunity).where(Opportunity.id == opportunity_id)
    )
    opportunity = opp_result.scalar_one_or_none()

    if opportunity is None:
        raise HTTPException(status_code=404, detail="Opportunity not found.")

    try:
        export_log = await push_opportunity_as_deal(db, user.id, integration, opportunity)

        return {
            "detail": "Opportunity pushed to HubSpot.",
            "deal_id": export_log.external_id,
            "export_id": str(export_log.id),
        }
    except HubSpotError as e:
        raise HTTPException(
            status_code=e.status_code or 400,
            detail=e.message,
        )


class BulkPushRequest(BaseModel):
    opportunity_ids: list[str]


@router.post("/hubspot/push-bulk")
async def push_bulk_to_hubspot(
    payload: BulkPushRequest,
    user: CurrentUser,
    db: DBSession,
) -> dict:
    """Push multiple opportunities to HubSpot as Deals."""
    if not payload.opportunity_ids:
        raise HTTPException(status_code=400, detail="No opportunity ids provided.")

    # Get active integration
    result = await db.execute(
        select(CrmIntegration).where(
            CrmIntegration.user_id == user.id,
            CrmIntegration.provider == CrmProvider.HUBSPOT,
            CrmIntegration.is_active.is_(True),
        )
    )
    integration = result.scalar_one_or_none()

    if integration is None:
        raise HTTPException(status_code=400, detail="HubSpot is not connected. Go to Settings → Integrations.")

    ids = [UUID(i) for i in payload.opportunity_ids]

    opp_result = await db.execute(
        select(Opportunity).where(Opportunity.id.in_(ids))
    )
    opportunities = opp_result.scalars().all()

    if not opportunities:
        raise HTTPException(status_code=404, detail="No opportunities found.")

    pushed = 0
    failed = 0
    errors: list[str] = []

    for opp in opportunities:
        try:
            await push_opportunity_as_deal(db, user.id, integration, opp)
            pushed += 1
        except HubSpotError as e:
            failed += 1
            errors.append(f"{opp.title[:50]}: {e.message}")

    return {
        "detail": f"Pushed {pushed} of {len(opportunities)} to HubSpot.",
        "pushed": pushed,
        "failed": failed,
        "errors": errors,
    }


# ── Export Log ──

class ExportLogItem(BaseModel):
    id: str
    opportunity_title: str
    opportunity_id: str
    external_id: str | None
    export_type: str
    status: str
    error_message: str | None
    created_at: str


@router.get("/export-log", response_model=list[ExportLogItem])
async def get_export_log(user: CurrentUser, db: DBSession) -> list[ExportLogItem]:
    """Get CRM export history for the current user."""
    result = await db.execute(
        select(CrmExportLog)
        .options(joinedload(CrmExportLog.integration))
        .join(Opportunity, CrmExportLog.opportunity_id == Opportunity.id)
        .add_columns(Opportunity.title)
        .where(CrmExportLog.user_id == user.id)
        .order_by(CrmExportLog.created_at.desc())
        .limit(100)
    )

    items = []

    for row in result.all():
        log = row[0]
        title = row[1]

        items.append(ExportLogItem(
            id=str(log.id),
            opportunity_title=title,
            opportunity_id=str(log.opportunity_id),
            external_id=log.external_id,
            export_type=log.export_type,
            status=log.status.value,
            error_message=log.error_message,
            created_at=log.created_at.isoformat(),
        ))

    return items

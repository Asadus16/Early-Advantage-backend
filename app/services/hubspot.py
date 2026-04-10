"""HubSpot CRM integration service."""

import logging
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.crm import CrmExportLog, CrmIntegration, CrmProvider, ExportStatus
from app.models.opportunity import Opportunity

logger = logging.getLogger(__name__)

HUBSPOT_BASE = "https://api.hubapi.com"


class HubSpotError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


async def _hubspot_request(
    method: str,
    path: str,
    token: str,
    json: dict | None = None,
) -> dict:
    """Make an authenticated request to HubSpot API."""
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.request(
            method, f"{HUBSPOT_BASE}{path}", headers=headers, json=json
        )

    if response.status_code == 429:
        raise HubSpotError("HubSpot rate limit exceeded. Try again later.", 429)

    if response.status_code >= 400:
        body = response.json() if response.text else {}
        msg = body.get("message", f"HubSpot returned {response.status_code}")
        raise HubSpotError(msg, response.status_code)

    return response.json() if response.text else {}


async def verify_token(token: str) -> dict:
    """Verify a HubSpot private app token by fetching account info."""
    return await _hubspot_request("GET", "/crm/v3/objects/deals?limit=1", token)


async def ensure_custom_properties(token: str) -> None:
    """Create custom deal properties if they don't exist. Idempotent."""
    custom_props = [
        {"name": "agency", "label": "Federal Agency", "type": "string", "fieldType": "text"},
        {"name": "naics_code", "label": "NAICS Code", "type": "string", "fieldType": "text"},
        {"name": "sam_gov_link", "label": "SAM.gov Link", "type": "string", "fieldType": "text"},
        {"name": "solicitation_number", "label": "Solicitation Number", "type": "string", "fieldType": "text"},
        {"name": "notice_type", "label": "Notice Type", "type": "string", "fieldType": "text"},
        {"name": "set_aside_code", "label": "Set-Aside Code", "type": "string", "fieldType": "text"},
    ]

    for prop in custom_props:
        try:
            await _hubspot_request(
                "POST",
                "/crm/v3/properties/deals",
                token,
                json={"groupName": "dealinformation", **prop},
            )
        except HubSpotError as e:
            # 409 = property already exists — that's fine
            if e.status_code != 409:
                logger.warning("Failed to create property %s: %s", prop["name"], e.message)


async def push_opportunity_as_deal(
    db: AsyncSession,
    user_id: UUID,
    integration: CrmIntegration,
    opportunity: Opportunity,
) -> CrmExportLog:
    """
    Push a federal opportunity to HubSpot as a Deal.
    Creates a contact for the POC if email is available.
    Returns the export log entry.
    """
    token = integration.access_token

    # Check if already exported
    existing = await db.execute(
        select(CrmExportLog).where(
            CrmExportLog.user_id == user_id,
            CrmExportLog.integration_id == integration.id,
            CrmExportLog.opportunity_id == opportunity.id,
        )
    )

    if existing.scalar_one_or_none() is not None:
        raise HubSpotError("This opportunity has already been exported to HubSpot.", 409)

    # Create export log entry
    export_log = CrmExportLog(
        user_id=user_id,
        integration_id=integration.id,
        opportunity_id=opportunity.id,
        export_type="deal",
        status=ExportStatus.PENDING,
    )
    db.add(export_log)
    await db.flush()

    try:
        # Step 1: Create contact if we have POC email
        contact_id = None

        if opportunity.contact_email:
            name_parts = (opportunity.contact_name or "").split(" ", 1)
            first_name = name_parts[0] if name_parts else ""
            last_name = name_parts[1] if len(name_parts) > 1 else ""

            try:
                contact_resp = await _hubspot_request(
                    "POST",
                    "/crm/v3/objects/contacts",
                    token,
                    json={
                        "properties": {
                            "email": opportunity.contact_email,
                            "firstname": first_name,
                            "lastname": last_name,
                            "phone": opportunity.contact_phone or "",
                            "jobtitle": "Contracting Officer",
                            "company": opportunity.department or "",
                        }
                    },
                )
                contact_id = contact_resp.get("id")
            except HubSpotError as e:
                # 409 = contact exists — try to find by email
                if e.status_code == 409:
                    try:
                        search_resp = await _hubspot_request(
                            "POST",
                            "/crm/v3/objects/contacts/search",
                            token,
                            json={
                                "filterGroups": [{
                                    "filters": [{
                                        "propertyName": "email",
                                        "operator": "EQ",
                                        "value": opportunity.contact_email,
                                    }]
                                }]
                            },
                        )
                        results = search_resp.get("results", [])

                        if results:
                            contact_id = results[0]["id"]
                    except HubSpotError:
                        pass
                else:
                    logger.warning("Failed to create contact: %s", e.message)

        # Step 2: Create deal (using only built-in HubSpot properties)
        notice_label = opportunity.notice_type.value.replace("_", " ").title() if opportunity.notice_type else "N/A"

        deal_properties: dict[str, Any] = {
            "dealname": opportunity.title,
            "dealstage": "appointmentscheduled",
            "pipeline": "default",
            "description": (
                f"Federal Contracting Opportunity — Early Advantage\n\n"
                f"Solicitation #: {opportunity.solicitation_number or 'N/A'}\n"
                f"Agency: {opportunity.department or 'N/A'}\n"
                f"NAICS Code: {opportunity.naics_code or 'N/A'}\n"
                f"Notice Type: {notice_label}\n"
                f"Set-Aside: {opportunity.set_aside_code or 'N/A'}\n"
                f"State: {opportunity.state or 'N/A'}\n"
                f"Contact: {opportunity.contact_name or 'N/A'}\n"
                f"Contact Email: {opportunity.contact_email or 'N/A'}\n"
                f"Contact Phone: {opportunity.contact_phone or 'N/A'}\n\n"
                f"SAM.gov Link: {opportunity.sam_gov_link or 'N/A'}"
            ),
        }

        if opportunity.response_deadline:
            deal_properties["closedate"] = opportunity.response_deadline.isoformat()

        deal_body: dict[str, Any] = {"properties": deal_properties}

        # Associate with contact if we have one
        if contact_id:
            deal_body["associations"] = [
                {
                    "to": {"id": contact_id},
                    "types": [
                        {
                            "associationCategory": "HUBSPOT_DEFINED",
                            "associationTypeId": 3,
                        }
                    ],
                }
            ]

        deal_resp = await _hubspot_request(
            "POST", "/crm/v3/objects/deals", token, json=deal_body
        )

        # Update export log
        export_log.external_id = deal_resp.get("id")
        export_log.status = ExportStatus.SUCCESS
        export_log.response_payload = deal_resp

    except HubSpotError as e:
        export_log.status = ExportStatus.FAILED
        export_log.error_message = e.message
        raise
    finally:
        await db.commit()
        await db.refresh(export_log)

    return export_log

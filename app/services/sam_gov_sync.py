"""
SAM.gov data sync service.

Maps SAM.gov API responses to our database models and handles
upsert logic (insert new, update existing, skip unchanged).
"""

import logging
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import async_session_factory
from app.models.opportunity import NoticeType, Opportunity
from app.models.reference import Agency
from app.models.sync_log import SyncLog, SyncStatus, SyncType
from app.services.sam_gov_client import fetch_all_opportunities

logger = logging.getLogger(__name__)

# Maps SAM.gov "type" field to our NoticeType enum
NOTICE_TYPE_MAP: dict[str, NoticeType] = {
    "Presolicitation": NoticeType.PRESOLICITATION,
    "Solicitation": NoticeType.SOLICITATION,
    "Combined Synopsis/Solicitation": NoticeType.COMBINED_SYNOPSIS,
    "Award Notice": NoticeType.AWARD_NOTICE,
    "Sources Sought": NoticeType.SOURCES_SOUGHT,
    "Special Notice": NoticeType.SPECIAL_NOTICE,
    "Intent to Bundle Requirements (DoD-Funded)": NoticeType.INTENT_TO_BUNDLE,
    "Sale of Surplus Property": NoticeType.SALE_OF_SURPLUS,
    "Fair Opportunity / Limited Sources Justification": NoticeType.FAIR_OPPORTUNITY,
}


def _parse_date(value: str | None) -> date | None:
    """Parse a date string from SAM.gov (YYYY-MM-DD or MM/DD/YYYY)."""
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def _parse_datetime(value: str | None) -> datetime | None:
    """Parse a datetime string from SAM.gov."""
    if not value:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            dt = datetime.strptime(value, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            continue
    return None


def _extract_primary_contact(raw: dict[str, Any]) -> dict[str, str | None]:
    """Extract primary point of contact from SAM.gov response."""
    contacts = raw.get("pointOfContact") or []
    primary = next(
        (c for c in contacts if c.get("type") == "primary"),
        contacts[0] if contacts else {},
    )
    secondary = next(
        (c for c in contacts if c.get("type") == "secondary"),
        {},
    )

    return {
        "contact_name": primary.get("fullName"),
        "contact_phone": primary.get("phone"),
        "contact_email": primary.get("email"),
        "secondary_contact_name": secondary.get("fullName"),
        "secondary_contact_email": secondary.get("email"),
    }


def _extract_place_of_performance(raw: dict[str, Any]) -> dict[str, str | None]:
    """Extract place of performance fields."""
    pop = raw.get("placeOfPerformance") or {}
    state_obj = pop.get("state") or {}
    city_obj = pop.get("city") or {}

    return {
        "state": state_obj.get("code"),
        "city": city_obj.get("name"),
        "zip_code": pop.get("zip"),
        "place_of_performance": pop.get("streetAddress"),
    }


def _extract_award(raw: dict[str, Any]) -> dict[str, Any]:
    """Extract award data if present."""
    award = raw.get("award") or {}

    if not award:
        return {}

    awardee = award.get("awardee") or {}

    result: dict[str, Any] = {}

    if award.get("amount"):
        try:
            result["award_amount"] = float(award["amount"])
        except (ValueError, TypeError):
            pass

    if award.get("date"):
        result["award_date"] = _parse_date(award["date"])

    if awardee.get("name"):
        result["awardee_name"] = awardee["name"]

    return result


async def _get_or_create_agency(
    db: AsyncSession,
    department: str | None,
    sub_tier: str | None,
) -> Agency | None:
    """Find or create an agency record from SAM.gov department/subTier."""
    name = sub_tier or department

    if not name:
        return None

    result = await db.execute(select(Agency).where(Agency.name == name))
    agency = result.scalar_one_or_none()

    if agency is None:
        agency = Agency(name=name, department=department)
        db.add(agency)
        await db.flush()

    return agency


def _map_opportunity(raw: dict[str, Any], agency_id: Any | None) -> dict[str, Any]:
    """Map a single SAM.gov opportunity record to our model fields."""
    contacts = _extract_primary_contact(raw)
    place = _extract_place_of_performance(raw)
    award = _extract_award(raw)

    now = datetime.now(timezone.utc)

    return {
        "title": raw.get("title", "Untitled"),
        "solicitation_number": raw.get("solicitationNumber"),
        "notice_id": raw.get("noticeId"),
        "naics_code": raw.get("naicsCode"),
        "posted_date": _parse_date(raw.get("postedDate")),
        "response_deadline": _parse_datetime(raw.get("responseDeadLine")),
        "archive_date": _parse_date(raw.get("archiveDate")),
        "agency_id": agency_id,
        "department": raw.get("department"),
        "sub_agency": raw.get("subTier"),
        "office": raw.get("office"),
        "base_type": raw.get("baseType"),
        "notice_type": NOTICE_TYPE_MAP.get(raw.get("type", "")),
        "set_aside_code": raw.get("typeOfSetAside"),
        "description": raw.get("description"),
        "sam_gov_link": raw.get("uiLink"),
        "is_active": raw.get("active", "Yes") == "Yes",
        "raw_data": raw,
        "synced_at": now,
        **contacts,
        **place,
        **award,
    }


async def run_sync(
    posted_from: date | None = None,
    posted_to: date | None = None,
    ptype: str = "p,r",
    sync_type: SyncType = SyncType.SCHEDULED,
) -> SyncLog:
    """
    Run a full SAM.gov sync cycle:
    1. Create a sync log entry
    2. Fetch all opportunities from SAM.gov
    3. Upsert into database (match by notice_id)
    4. Update sync log with results
    """
    async with async_session_factory() as db:
        sync_log = SyncLog(
            started_at=datetime.now(timezone.utc),
            status=SyncStatus.RUNNING,
            sync_type=sync_type,
        )
        db.add(sync_log)
        await db.commit()

        try:
            records = await fetch_all_opportunities(
                posted_from=posted_from,
                posted_to=posted_to,
                ptype=ptype,
            )

            sync_log.records_fetched = len(records)
            api_calls = max(1, (len(records) // 1000) + 1)
            sync_log.api_calls_made = api_calls

            created = 0
            updated = 0
            skipped = 0
            new_opportunities: list[Opportunity] = []

            for raw in records:
                notice_id = raw.get("noticeId")

                if not notice_id:
                    skipped += 1
                    continue

                # Get or create agency
                agency = await _get_or_create_agency(
                    db, raw.get("department"), raw.get("subTier")
                )
                agency_id = agency.id if agency else None

                # Check if opportunity already exists
                result = await db.execute(
                    select(Opportunity).where(Opportunity.notice_id == notice_id)
                )
                existing = result.scalar_one_or_none()

                mapped = _map_opportunity(raw, agency_id)

                if existing is None:
                    opp = Opportunity(**mapped)
                    db.add(opp)
                    new_opportunities.append(opp)
                    created += 1
                else:
                    for key, value in mapped.items():
                        if key != "raw_data" and getattr(existing, key) != value:
                            setattr(existing, key, value)
                    existing.raw_data = raw
                    existing.synced_at = datetime.now(timezone.utc)
                    updated += 1

            await db.commit()

            # Fan out alerts for newly created opportunities
            if new_opportunities:
                try:
                    from app.services.alerts import fan_out_alerts_for_opportunities
                    await fan_out_alerts_for_opportunities(db, new_opportunities)
                except Exception as exc:
                    logger.exception("Alert fan-out failed: %s", exc)

            sync_log.records_created = created
            sync_log.records_updated = updated
            sync_log.records_skipped = skipped
            sync_log.status = SyncStatus.COMPLETED
            sync_log.completed_at = datetime.now(timezone.utc)

            logger.info(
                "Sync complete: fetched=%d created=%d updated=%d skipped=%d",
                len(records), created, updated, skipped,
            )

        except Exception as e:
            sync_log.status = SyncStatus.FAILED
            sync_log.error_message = str(e)[:1000]
            sync_log.completed_at = datetime.now(timezone.utc)
            logger.exception("Sync failed: %s", e)

        await db.commit()
        await db.refresh(sync_log)

        return sync_log

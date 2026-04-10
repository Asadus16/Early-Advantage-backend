"""
Batch fetch: Makes up to 9 API calls to SAM.gov (saving 1 for testing).
Fetches the LATEST data, skipping records we already have.

Usage: PYTHONPATH=. ./venv/bin/python -m app.scripts.fetch_batch

Each call fetches 1000 records = up to 9000 new records total.
"""

import asyncio
import logging
from datetime import datetime, timezone

import httpx

from app.core.config import settings
from app.db.session import async_session_factory
from app.models.opportunity import NoticeType, Opportunity
from app.models.reference import Agency
from sqlalchemy import select

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
logger = logging.getLogger(__name__)

SAM_URL = "https://api.sam.gov/prod/opportunities/v2/search"
MAX_CALLS = 9  # Save 1 call for testing

NOTICE_TYPE_MAP = {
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


def parse_date(val):
    if not val:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(val, fmt).date()
        except ValueError:
            continue
    return None


def parse_datetime(val):
    if not val:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            dt = datetime.strptime(val, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            continue
    return None


async def fetch_page(client, offset):
    """Fetch one page of 1000 records. Returns (records, total) or None on error."""
    params = {
        "api_key": settings.sam_gov_api_key,
        "postedFrom": "01/01/2026",
        "postedTo": "04/04/2026",
        "ptype": "p,r,o,k,a,s",
        "limit": 1000,
        "offset": offset,
    }

    resp = await client.get(SAM_URL, params=params)

    if resp.status_code == 429 or resp.status_code == 404:
        logger.error("Rate limited at offset %d (status %d). Stopping.", offset, resp.status_code)
        return None

    if resp.status_code != 200:
        logger.error("API error %d at offset %d", resp.status_code, offset)
        return None

    data = resp.json()

    return data.get("opportunitiesData", []), data.get("totalRecords", 0)


async def save_records(records):
    """Save records to DB, skipping duplicates. Returns (created, skipped)."""
    now = datetime.now(timezone.utc)
    created = 0
    skipped = 0
    agency_cache = {}

    async with async_session_factory() as db:
        for raw in records:
            notice_id = raw.get("noticeId")

            if not notice_id:
                skipped += 1
                continue

            # Skip if exists
            existing = await db.execute(
                select(Opportunity.id).where(Opportunity.notice_id == notice_id)
            )

            if existing.scalar_one_or_none() is not None:
                skipped += 1
                continue

            # Agency from fullParentPathName
            path = raw.get("fullParentPathName", "")
            parts = path.split(".") if path else []
            dept_name = parts[0].strip() if parts else None
            sub_tier = parts[1].strip() if len(parts) > 1 else None

            agency_id = None

            if dept_name:
                if dept_name not in agency_cache:
                    result = await db.execute(select(Agency).where(Agency.name == dept_name))
                    agency = result.scalar_one_or_none()

                    if agency is None:
                        agency = Agency(name=dept_name, department=dept_name)
                        db.add(agency)
                        await db.flush()

                    agency_cache[dept_name] = agency

                agency_id = agency_cache[dept_name].id

            # Contacts
            contacts = raw.get("pointOfContact") or []
            primary = next((c for c in contacts if c.get("type") == "primary"), contacts[0] if contacts else {})
            secondary = next((c for c in contacts if c.get("type") == "secondary"), {})

            # Place of performance
            pop = raw.get("placeOfPerformance") or {}
            state_obj = pop.get("state") or {}
            city_obj = pop.get("city") or {}
            raw_state = state_obj.get("code")
            state_code = raw_state if raw_state and len(raw_state) == 2 else None

            # Award
            award = raw.get("award") or {}
            awardee = award.get("awardee") or {}
            award_amount = None

            if award.get("amount"):
                try:
                    award_amount = float(award["amount"])
                except (ValueError, TypeError):
                    pass

            opp = Opportunity(
                title=raw.get("title", "Untitled"),
                solicitation_number=raw.get("solicitationNumber"),
                notice_id=notice_id,
                naics_code=raw.get("naicsCode"),
                posted_date=parse_date(raw.get("postedDate")),
                response_deadline=parse_datetime(raw.get("responseDeadLine")),
                archive_date=parse_date(raw.get("archiveDate")),
                agency_id=agency_id,
                department=dept_name,
                sub_agency=sub_tier,
                office=raw.get("office"),
                state=state_code,
                city=city_obj.get("name"),
                zip_code=pop.get("zip"),
                country="USA",
                place_of_performance=pop.get("streetAddress"),
                base_type=raw.get("baseType"),
                notice_type=NOTICE_TYPE_MAP.get(raw.get("type", "")),
                set_aside_code=raw.get("typeOfSetAside") if raw.get("typeOfSetAside") not in (None, "", "NONE") else None,
                description=raw.get("description"),
                sam_gov_link=raw.get("uiLink"),
                award_amount=award_amount,
                award_date=parse_date(award.get("date")),
                awardee_name=awardee.get("name"),
                contact_name=primary.get("fullName"),
                contact_phone=primary.get("phone"),
                contact_email=primary.get("email"),
                secondary_contact_name=secondary.get("fullName"),
                secondary_contact_email=secondary.get("email"),
                is_active=raw.get("active", "Yes") == "Yes",
                raw_data=raw,
                synced_at=now,
            )

            db.add(opp)
            created += 1

        await db.commit()

    return created, skipped


async def main():
    total_created = 0
    total_skipped = 0
    calls_made = 0

    async with httpx.AsyncClient(timeout=60.0) as client:
        for page_num in range(MAX_CALLS):
            offset = page_num * 1000

            logger.info("=== Call %d/%d (offset=%d) ===", page_num + 1, MAX_CALLS, offset)

            result = await fetch_page(client, offset)

            if result is None:
                logger.info("Stopping due to error or rate limit.")
                break

            records, total_available = result
            calls_made += 1

            logger.info("Fetched %d records (total available: %d)", len(records), total_available)

            if not records:
                logger.info("No more records.")
                break

            created, skipped = await save_records(records)
            total_created += created
            total_skipped += skipped

            logger.info("Page result: created=%d skipped=%d", created, skipped)

            # Check if we've fetched everything
            if offset + len(records) >= total_available:
                logger.info("All records fetched!")
                break

            # Small delay between calls
            await asyncio.sleep(1)

    logger.info("=== DONE === Calls: %d | Created: %d | Skipped: %d", calls_made, total_created, total_skipped)


if __name__ == "__main__":
    asyncio.run(main())

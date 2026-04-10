"""
One-time fetch: Makes a SINGLE API call to SAM.gov and stores results.
Usage: PYTHONPATH=. ./venv/bin/python -m app.scripts.fetch_once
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

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

SAM_URL = "https://api.sam.gov/prod/opportunities/v2/search"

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


async def main():
    # === STEP 1: Single API call ===
    params = {
        "api_key": settings.sam_gov_api_key,
        "postedFrom": "03/01/2026",
        "postedTo": "03/31/2026",
        "ptype": "p,r",
        "limit": 500,
        "offset": 0,
    }

    logger.info("Making 1 API call to SAM.gov: limit=500, ptype=p,r, Mar 2026")

    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.get(SAM_URL, params=params)

    if resp.status_code != 200:
        logger.error("API returned %d: %s", resp.status_code, resp.text[:300])
        return

    data = resp.json()
    records = data.get("opportunitiesData", [])
    total_available = data.get("totalRecords", 0)

    logger.info("API returned %d records (total available: %d)", len(records), total_available)

    if not records:
        logger.info("No records to save.")
        return

    # === STEP 2: Save to DB ===
    now = datetime.now(timezone.utc)
    created = 0
    skipped = 0
    agency_cache: dict[str, Agency] = {}

    async with async_session_factory() as db:
        for raw in records:
            notice_id = raw.get("noticeId")
            if not notice_id:
                skipped += 1
                continue

            # Check duplicate
            existing = await db.execute(
                select(Opportunity).where(Opportunity.notice_id == notice_id)
            )
            if existing.scalar_one_or_none() is not None:
                skipped += 1
                continue

            # Extract department from fullParentPathName
            path = raw.get("fullParentPathName", "")
            path_parts = path.split(".") if path else []
            dept_name = path_parts[0].strip() if path_parts else None
            sub_tier = path_parts[1].strip() if len(path_parts) > 1 else None

            # Get or create agency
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

            # Extract contacts
            contacts = raw.get("pointOfContact") or []
            primary = next((c for c in contacts if c.get("type") == "primary"), contacts[0] if contacts else {})
            secondary = next((c for c in contacts if c.get("type") == "secondary"), {})

            # Extract place of performance
            pop = raw.get("placeOfPerformance") or {}
            state_obj = pop.get("state") or {}
            city_obj = pop.get("city") or {}

            # Sanitize state — must be exactly 2 chars
            raw_state = state_obj.get("code")
            state_code = raw_state if raw_state and len(raw_state) == 2 else None

            # Extract award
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

    logger.info("Done! Created: %d, Skipped: %d", created, skipped)

    # === STEP 3 (optional): Fetch descriptions ===
    # Enable this once the API rate limit is upgraded to 1000/day
    FETCH_DESCRIPTIONS = False

    if FETCH_DESCRIPTIONS:
        logger.info("Fetching descriptions for %d opportunities...", created)
        desc_url = "https://api.sam.gov/prod/opportunities/v1/noticedesc"
        fetched = 0

        async with async_session_factory() as db:
            result = await db.execute(
                select(Opportunity).where(
                    Opportunity.description.startswith("http")
                )
            )
            opps = result.scalars().all()

            async with httpx.AsyncClient(timeout=15.0) as client:
                for opp in opps:
                    if not opp.notice_id:
                        continue

                    try:
                        resp = await client.get(
                            desc_url,
                            params={"noticeid": opp.notice_id, "api_key": settings.sam_gov_api_key},
                        )

                        if resp.status_code == 200:
                            data = resp.json()
                            html = data.get("description") or data.get("description2")

                            if html:
                                opp.description = html
                                fetched += 1

                        elif resp.status_code == 429:
                            logger.warning("Rate limited during description fetch. Stopping.")
                            break

                    except Exception as e:
                        logger.warning("Failed to fetch description for %s: %s", opp.notice_id, e)

                    # Be respectful — small delay between calls
                    await asyncio.sleep(0.5)

            await db.commit()

        logger.info("Descriptions fetched: %d", fetched)


if __name__ == "__main__":
    asyncio.run(main())

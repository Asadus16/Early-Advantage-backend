"""
Backfill department and agency from raw_data->fullParentPathName.
Usage: PYTHONPATH=. ./venv/bin/python -m app.scripts.backfill_agencies
"""

import asyncio
import logging

from sqlalchemy import select, update

from app.db.session import async_session_factory
from app.models.opportunity import Opportunity
from app.models.reference import Agency

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def main():
    async with async_session_factory() as db:
        result = await db.execute(select(Opportunity).where(Opportunity.department.is_(None)))
        opportunities = result.scalars().all()

        logger.info("Found %d opportunities missing department", len(opportunities))

        agency_cache: dict[str, Agency] = {}
        updated = 0

        for opp in opportunities:
            raw = opp.raw_data or {}
            path = raw.get("fullParentPathName", "")

            if not path:
                continue

            parts = path.split(".")
            department = parts[0].strip() if parts else None
            sub_tier = parts[1].strip() if len(parts) > 1 else None

            if not department:
                continue

            # Get or create agency
            if department not in agency_cache:
                ag_result = await db.execute(select(Agency).where(Agency.name == department))
                agency = ag_result.scalar_one_or_none()

                if agency is None:
                    agency = Agency(name=department, department=department)
                    db.add(agency)
                    await db.flush()

                agency_cache[department] = agency

            opp.department = department
            opp.sub_agency = sub_tier
            opp.agency_id = agency_cache[department].id
            updated += 1

        await db.commit()

        logger.info("Updated %d opportunities, created %d agencies", updated, len(agency_cache))


if __name__ == "__main__":
    asyncio.run(main())

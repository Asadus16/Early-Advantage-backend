"""SAM.gov Opportunities API v2 client."""

import asyncio
import logging
from datetime import date, timedelta
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

SAM_GOV_SEARCH_URL = "https://api.sam.gov/opportunities/v2/search"
SAM_GOV_DESCRIPTION_URL = "https://api.sam.gov/opportunities/v1/noticedesc"

# Default notice types: Pre-Solicitation + Sources Sought (Early Advantage focus)
DEFAULT_PTYPES = "p,r"

# Max records per API call
MAX_LIMIT = 1000


class SamGovApiError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


async def fetch_opportunities(
    posted_from: date | None = None,
    posted_to: date | None = None,
    ptype: str = DEFAULT_PTYPES,
    ncode: str | None = None,
    state: str | None = None,
    type_of_set_aside: str | None = None,
    limit: int = MAX_LIMIT,
    offset: int = 0,
) -> dict[str, Any]:
    """
    Fetch opportunities from SAM.gov API.

    Returns the raw JSON response containing totalRecords,
    limit, offset, and opportunitiesData.
    """
    if posted_from is None:
        posted_from = date.today() - timedelta(days=30)

    if posted_to is None:
        posted_to = date.today()

    # Build URL string directly — SAM.gov rejects params dict encoding
    query_parts = [
        f"api_key={settings.sam_gov_api_key}",
        f"postedFrom={posted_from.strftime('%m/%d/%Y')}",
        f"postedTo={posted_to.strftime('%m/%d/%Y')}",
        f"ptype={ptype}",
        f"limit={limit}",
        f"offset={offset}",
    ]

    if ncode:
        query_parts.append(f"ncode={ncode}")
    if state:
        query_parts.append(f"state={state}")
    if type_of_set_aside:
        query_parts.append(f"typeOfSetAside={type_of_set_aside}")

    url = f"{SAM_GOV_SEARCH_URL}?{'&'.join(query_parts)}"

    max_retries = 3

    async with httpx.AsyncClient(timeout=30.0) as client:
        for attempt in range(max_retries):
            response = await client.get(url)

            if response.status_code == 429:
                wait = 2 ** (attempt + 1) * 30  # 60s, 120s, 240s
                logger.warning("SAM.gov rate limited, retrying in %ds...", wait)
                await asyncio.sleep(wait)
                continue

            break

    if response.status_code != 200:
        logger.error(
            "SAM.gov API error: status=%d body=%s",
            response.status_code,
            response.text[:500],
        )
        raise SamGovApiError(
            f"SAM.gov returned {response.status_code}",
            status_code=response.status_code,
        )

    return response.json()


async def fetch_all_opportunities(
    posted_from: date | None = None,
    posted_to: date | None = None,
    ptype: str = DEFAULT_PTYPES,
    ncode: str | None = None,
    state: str | None = None,
    type_of_set_aside: str | None = None,
) -> list[dict[str, Any]]:
    """
    Fetch ALL opportunities across all pages for the given filters.
    Handles pagination automatically.
    """
    all_records: list[dict[str, Any]] = []
    offset = 0

    while True:
        data = await fetch_opportunities(
            posted_from=posted_from,
            posted_to=posted_to,
            ptype=ptype,
            ncode=ncode,
            state=state,
            type_of_set_aside=type_of_set_aside,
            limit=MAX_LIMIT,
            offset=offset,
        )

        records = data.get("opportunitiesData", [])
        total = data.get("totalRecords", 0)

        all_records.extend(records)
        logger.info(
            "SAM.gov fetch: offset=%d fetched=%d total=%d",
            offset, len(records), total,
        )

        if not records or len(all_records) >= total:
            break

        offset += len(records)

    return all_records


async def fetch_opportunity_description(notice_id: str) -> str | None:
    """Fetch the full HTML description for a specific opportunity."""
    params = {
        "api_key": settings.sam_gov_api_key,
        "noticeid": notice_id,
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.get(SAM_GOV_DESCRIPTION_URL, params=params)

    if response.status_code != 200:
        logger.warning(
            "Failed to fetch description for notice %s: %d",
            notice_id, response.status_code,
        )
        return None

    data = response.json()

    return data.get("description", None)

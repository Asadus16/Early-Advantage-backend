"""Shared query helpers for API endpoints."""

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Select

from app.models.naics import UserNaicsWatchlist
from app.models.opportunity import Opportunity
from app.models.user import User


# Wizard / settings labels → canonical SAM.gov department strings.
# SAM stores agencies in shouty inconsistent format ("DEPT OF DEFENSE",
# "HOMELAND SECURITY, DEPARTMENT OF", ...), so we normalize on save.
AGENCY_LABEL_TO_DB: dict[str, str] = {
    "Department of Defense (DoD)": "DEPT OF DEFENSE",
    "Department of Defense": "DEPT OF DEFENSE",
    "DoD": "DEPT OF DEFENSE",
    "Department of Homeland Security (DHS)": "HOMELAND SECURITY, DEPARTMENT OF",
    "DHS": "HOMELAND SECURITY, DEPARTMENT OF",
    "Department of Veterans Affairs (VA)": "VETERANS AFFAIRS, DEPARTMENT OF",
    "VA": "VETERANS AFFAIRS, DEPARTMENT OF",
    "GSA": "GENERAL SERVICES ADMINISTRATION",
    "NASA": "NATIONAL AERONAUTICS AND SPACE ADMINISTRATION",
    "HHS": "HEALTH AND HUMAN SERVICES, DEPARTMENT OF",
    "Department of Health and Human Services": "HEALTH AND HUMAN SERVICES, DEPARTMENT OF",
    "Department of Energy": "ENERGY, DEPARTMENT OF",
    "DOE": "ENERGY, DEPARTMENT OF",
    "Department of Justice": "JUSTICE, DEPARTMENT OF",
    "DOJ": "JUSTICE, DEPARTMENT OF",
    "Department of Agriculture": "AGRICULTURE, DEPARTMENT OF",
    "USDA": "AGRICULTURE, DEPARTMENT OF",
    "Department of Commerce": "COMMERCE, DEPARTMENT OF",
    "Department of the Interior": "INTERIOR, DEPARTMENT OF THE",
    "Department of Transportation": "TRANSPORTATION, DEPARTMENT OF",
    "DOT": "TRANSPORTATION, DEPARTMENT OF",
    "Department of the Treasury": "TREASURY, DEPARTMENT OF THE",
    "EPA": "ENVIRONMENTAL PROTECTION AGENCY",
}


def normalize_agencies(values: list[str] | None) -> list[str]:
    """Convert user-friendly agency labels into the SAM.gov department format."""
    if not values:
        return []
    out: list[str] = []
    for v in values:
        if not v:
            continue
        out.append(AGENCY_LABEL_TO_DB.get(v.strip(), v.strip()))
    return out


def apply_preference_defaults(
    query: Select,
    user: User,
    *,
    skip_naics: bool = False,
    skip_agency: bool = False,
    skip_notice_type: bool = False,
) -> Select:
    """
    Apply the user's onboarding/preference defaults to an Opportunity query.

    Each `skip_*` flag lets the caller bypass a specific default when an
    explicit filter for that field is already present in the request.
    """
    prefs = user.preferences or {}

    if not skip_naics:
        codes = prefs.get("default_naics_codes") or []
        if codes:
            query = query.where(
                or_(*(Opportunity.naics_code.startswith(c) for c in codes))
            )

    if not skip_agency:
        agencies = prefs.get("default_agencies") or []
        if agencies:
            like_clauses = [
                Opportunity.department.ilike(f"%{a}%") for a in agencies
            ]
            query = query.where(or_(*like_clauses))

    if not skip_notice_type:
        notice_types = prefs.get("default_notice_types") or []
        if notice_types:
            query = query.where(Opportunity.notice_type.in_(notice_types))

    return query


async def apply_watchlist_filter(
    query: Select,
    user: User,
    db: AsyncSession,
) -> Select:
    """
    If user has naics_filter_mode=watchlist and has codes in their watchlist,
    restrict the query to only those NAICS codes.
    """
    prefs = user.preferences or {}

    if prefs.get("naics_filter_mode") != "watchlist":
        return query

    result = await db.execute(
        select(UserNaicsWatchlist.naics_code).where(
            UserNaicsWatchlist.user_id == user.id
        )
    )
    codes = [row[0] for row in result.all()]

    if codes:
        query = query.where(Opportunity.naics_code.in_(codes))

    return query

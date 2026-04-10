import logging

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

from app.api.deps import CurrentUser, DBSession
from app.api.v1.helpers import normalize_agencies
from app.models.naics import UserNaicsWatchlist
from app.schemas.onboarding import OnboardingData, OnboardingResponse

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("", response_model=OnboardingResponse)
async def get_onboarding(user: CurrentUser) -> OnboardingResponse:
    return OnboardingResponse(
        onboarding=user.onboarding,
        onboarding_completed=user.onboarding_completed,
    )


@router.post("", response_model=OnboardingResponse)
async def submit_onboarding(
    payload: OnboardingData,
    user: CurrentUser,
    db: DBSession,
) -> OnboardingResponse:
    """
    Submit the onboarding wizard. Stores the data, marks as completed,
    updates the user's basic info, and seeds their NAICS watchlist.
    """
    # Update user's basic info
    user.first_name = payload.first_name
    user.last_name = payload.last_name
    user.company_name = payload.company_name

    # Save onboarding data
    user.onboarding = payload.model_dump()
    user.onboarding_completed = True
    flag_modified(user, "onboarding")

    # Update preferences with onboarding choices.
    # Build a new dict to guarantee SQLAlchemy's change detection fires on
    # the JSONB column (in-place mutations are not always tracked).
    new_prefs = dict(user.preferences or {})

    if payload.notice_types:
        new_prefs["default_notice_types"] = list(payload.notice_types)

    if payload.naics_codes:
        new_prefs["default_naics_codes"] = [c for c in payload.naics_codes if c]

    if payload.target_agencies:
        new_prefs["default_agencies"] = normalize_agencies(payload.target_agencies)

    user.preferences = new_prefs
    flag_modified(user, "preferences")

    logger.info(
        "Onboarding submit user=%s naics=%s agencies=%s notice_types=%s",
        user.email,
        new_prefs.get("default_naics_codes"),
        new_prefs.get("default_agencies"),
        new_prefs.get("default_notice_types"),
    )

    # Seed NAICS watchlist from onboarding
    if payload.naics_codes:
        existing_result = await db.execute(
            select(UserNaicsWatchlist.naics_code).where(
                UserNaicsWatchlist.user_id == user.id
            )
        )
        existing_codes = {row[0] for row in existing_result.all()}

        seen: set[str] = set()
        for code in payload.naics_codes:
            if not code or code in existing_codes or code in seen:
                continue
            seen.add(code)
            db.add(UserNaicsWatchlist(user_id=user.id, naics_code=code))

    await db.commit()
    await db.refresh(user)

    return OnboardingResponse(
        onboarding=user.onboarding,
        onboarding_completed=user.onboarding_completed,
    )


@router.post("/skip")
async def skip_onboarding(user: CurrentUser, db: DBSession) -> dict[str, str]:
    """Skip onboarding for users who don't want to fill it out now."""
    user.onboarding_completed = True
    await db.commit()

    return {"detail": "Onboarding skipped."}

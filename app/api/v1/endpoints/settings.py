from fastapi import APIRouter, HTTPException
from sqlalchemy import delete, select

from app.api.deps import CurrentUser, DBSession
from app.api.v1.helpers import normalize_agencies
from app.core.security import hash_password, verify_password
from app.models.naics import UserNaicsWatchlist
from app.schemas.auth import UserResponse
from app.schemas.settings import (
    PasswordChange,
    PreferencesResponse,
    PreferencesUpdate,
    ProfileUpdate,
    WatchlistItem,
    WatchlistResponse,
)

router = APIRouter()

DEFAULT_PREFERENCES = {
    "email_digest": True,
    "digest_frequency": "weekly",
    "notify_new_matches": True,
    "notify_deadline_reminders": True,
    "default_notice_types": ["sources_sought", "presolicitation"],
    "default_set_asides": [],
    "default_state": None,
    "default_naics_codes": [],
    "default_agencies": [],
    "naics_filter_mode": "all",
    "alerts_enabled": True,
    "alert_naics_codes": [],
    "alert_agencies": [],
    "alert_notice_types": [],
}


# ── Preferences ──

@router.get("/preferences", response_model=PreferencesResponse)
async def get_preferences(user: CurrentUser) -> PreferencesResponse:
    prefs = {**DEFAULT_PREFERENCES, **(user.preferences or {})}

    return PreferencesResponse(**prefs)


@router.patch("/preferences", response_model=PreferencesResponse)
async def update_preferences(
    payload: PreferencesUpdate,
    user: CurrentUser,
    db: DBSession,
) -> PreferencesResponse:
    current = {**DEFAULT_PREFERENCES, **(user.preferences or {})}

    updates = payload.model_dump(exclude_none=True)

    if "default_agencies" in updates:
        updates["default_agencies"] = normalize_agencies(updates["default_agencies"])

    if "alert_agencies" in updates:
        updates["alert_agencies"] = normalize_agencies(updates["alert_agencies"])

    for key, value in updates.items():
        current[key] = value

    user.preferences = current
    await db.commit()
    await db.refresh(user)

    return PreferencesResponse(**current)


# ── Profile ──

@router.get("/profile", response_model=UserResponse)
async def get_profile(user: CurrentUser) -> UserResponse:
    return UserResponse.model_validate(user)


@router.patch("/profile", response_model=UserResponse)
async def update_profile(
    payload: ProfileUpdate,
    user: CurrentUser,
    db: DBSession,
) -> UserResponse:
    updates = payload.model_dump(exclude_none=True)

    for key, value in updates.items():
        setattr(user, key, value)

    await db.commit()
    await db.refresh(user)

    return UserResponse.model_validate(user)


@router.post("/change-password")
async def change_password(
    payload: PasswordChange,
    user: CurrentUser,
    db: DBSession,
) -> dict[str, str]:
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")

    if not payload.validate_passwords_match():
        raise HTTPException(status_code=400, detail="New passwords do not match.")

    user.password_hash = hash_password(payload.new_password)
    await db.commit()

    return {"detail": "Password changed successfully."}


# ── NAICS Watchlist ──

@router.get("/watchlist", response_model=WatchlistResponse)
async def get_watchlist(user: CurrentUser, db: DBSession) -> WatchlistResponse:
    result = await db.execute(
        select(UserNaicsWatchlist.naics_code)
        .where(UserNaicsWatchlist.user_id == user.id)
        .order_by(UserNaicsWatchlist.naics_code)
    )
    codes = [row[0] for row in result.all()]

    return WatchlistResponse(naics_codes=codes, total=len(codes))


MAX_WATCHLIST_CODES = 3


@router.post("/watchlist", status_code=201)
async def add_to_watchlist(
    payload: WatchlistItem,
    user: CurrentUser,
    db: DBSession,
) -> dict[str, str]:
    count_result = await db.execute(
        select(UserNaicsWatchlist).where(UserNaicsWatchlist.user_id == user.id)
    )
    current = count_result.scalars().all()

    if len(current) >= MAX_WATCHLIST_CODES:
        raise HTTPException(
            status_code=400,
            detail=f"Watchlist limit reached. You can track up to {MAX_WATCHLIST_CODES} NAICS codes.",
        )

    if any(w.naics_code == payload.naics_code for w in current):
        raise HTTPException(status_code=409, detail="NAICS code already in watchlist.")

    entry = UserNaicsWatchlist(user_id=user.id, naics_code=payload.naics_code)

    db.add(entry)
    await db.commit()

    return {"detail": f"Added {payload.naics_code} to watchlist."}


@router.delete("/watchlist/{naics_code}")
async def remove_from_watchlist(
    naics_code: str,
    user: CurrentUser,
    db: DBSession,
) -> dict[str, str]:
    result = await db.execute(
        select(UserNaicsWatchlist).where(
            UserNaicsWatchlist.user_id == user.id,
            UserNaicsWatchlist.naics_code == naics_code,
        )
    )
    entry = result.scalar_one_or_none()

    if entry is None:
        raise HTTPException(status_code=404, detail="NAICS code not in watchlist.")

    await db.delete(entry)
    await db.commit()

    return {"detail": f"Removed {naics_code} from watchlist."}

"""Alert generation service.

When new opportunities are ingested, this checks every active user's saved
preferences (default_naics_codes / default_agencies / default_notice_types)
and creates Alert rows + pushes a real-time payload over the WebSocket.
"""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.alert import Alert, AlertType
from app.models.opportunity import Opportunity
from app.models.user import User
from app.services.ws_manager import manager


def _matches(opp: Opportunity, prefs: dict) -> bool:
    """Return True if the opportunity satisfies the user's alert filters.

    Alert filters are independent from the user's browse/dashboard filters.
    If the user has not configured ANY alert filter, no alerts fire — opting in
    requires explicitly choosing what to be alerted on.
    """
    if prefs.get("alerts_enabled") is False:
        return False

    naics = prefs.get("alert_naics_codes") or []
    agencies = prefs.get("alert_agencies") or []
    notice_types = prefs.get("alert_notice_types") or []

    if not naics and not agencies and not notice_types:
        return False

    if naics and not any(
        opp.naics_code and opp.naics_code.startswith(c) for c in naics
    ):
        return False

    if agencies:
        dept = (opp.department or "").lower()
        if not any(a.lower() in dept for a in agencies):
            return False

    if notice_types:
        nt = opp.notice_type.value if opp.notice_type else None
        if nt not in notice_types:
            return False

    return True


def _alert_payload(alert: Alert, opp: Opportunity | None) -> dict:
    return {
        "id": str(alert.id),
        "title": alert.title,
        "message": alert.message,
        "alert_type": alert.alert_type.value,
        "is_read": alert.is_read,
        "created_at": alert.created_at.isoformat(),
        "opportunity_id": str(alert.opportunity_id) if alert.opportunity_id else None,
        "opportunity": (
            {
                "id": str(opp.id),
                "title": opp.title,
                "naics_code": opp.naics_code,
                "department": opp.department,
                "notice_type": opp.notice_type.value if opp.notice_type else None,
            }
            if opp
            else None
        ),
    }


async def fan_out_alerts_for_opportunities(
    db: AsyncSession,
    opportunities: list[Opportunity],
) -> int:
    """For each new opportunity, create alerts for every matching user.

    Returns the number of alerts that were created (and broadcast).
    """
    if not opportunities:
        return 0

    users_result = await db.execute(
        select(User).where(User.is_active.is_(True))
    )
    users = users_result.scalars().all()

    if not users:
        return 0

    created = 0
    for opp in opportunities:
        for user in users:
            prefs = user.preferences or {}
            if not _matches(opp, prefs):
                continue

            alert = Alert(
                user_id=user.id,
                opportunity_id=opp.id,
                alert_type=AlertType.NAICS_MATCH,
                title=opp.title[:255] if opp.title else "New federal opportunity",
                message=(
                    f"Matches your filters · {opp.department or 'Federal agency'}"
                    + (f" · NAICS {opp.naics_code}" if opp.naics_code else "")
                ),
                is_read=False,
            )
            db.add(alert)

            try:
                await db.flush()
            except IntegrityError:
                # Already alerted on this user/opportunity pair — skip silently
                await db.rollback()
                continue

            created += 1

            await manager.send_to_user(
                str(user.id),
                {"type": "new_alert", "alert": _alert_payload(alert, opp)},
            )

    if created:
        await db.commit()

    return created

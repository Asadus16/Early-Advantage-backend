from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter
from sqlalchemy import case, cast, func, select, Date
from sqlalchemy.orm import joinedload

from app.api.deps import CurrentUser, DBSession
from app.api.v1.helpers import apply_preference_defaults
from app.models.opportunity import Opportunity, SavedOpportunity
from app.models.reference import Agency

router = APIRouter()


@router.get("/stats")
async def get_dashboard_stats(db: DBSession, user: CurrentUser) -> dict:
    """Aggregated dashboard statistics from live opportunity data."""
    now = datetime.now(timezone.utc)
    week_ago = now - timedelta(days=7)
    soon = now + timedelta(days=14)

    active = Opportunity.is_active.is_(True)

    def _scoped(stmt):
        """Apply user preference defaults to an aggregate query."""
        return apply_preference_defaults(stmt, user)

    # Core counts
    total_result = await db.execute(
        _scoped(select(func.count()).select_from(Opportunity).where(active))
    )
    total = total_result.scalar() or 0

    new_week_result = await db.execute(
        _scoped(
            select(func.count())
            .select_from(Opportunity)
            .where(active, Opportunity.posted_date >= week_ago.date())
        )
    )
    new_this_week = new_week_result.scalar() or 0

    expiring_result = await db.execute(
        _scoped(
            select(func.count())
            .select_from(Opportunity)
            .where(
                active,
                Opportunity.response_deadline.is_not(None),
                Opportunity.response_deadline > now,
                Opportunity.response_deadline <= soon,
            )
        )
    )
    expiring_soon = expiring_result.scalar() or 0

    saved_result = await db.execute(
        select(func.count()).where(SavedOpportunity.user_id == user.id)
    )
    saved_count = saved_result.scalar() or 0

    # By notice type — don't filter by default_notice_types here so the
    # breakdown still shows the user every notice type that matches their
    # NAICS / agency profile.
    type_result = await db.execute(
        apply_preference_defaults(
            select(
                cast(Opportunity.notice_type, type_=Opportunity.notice_type.type),
                func.count(),
            )
            .where(active)
            .group_by(Opportunity.notice_type),
            user,
            skip_notice_type=True,
        )
    )
    by_notice_type = {
        (row[0] or "unknown"): row[1] for row in type_result.all()
    }

    # By agency (top 10) — don't restrict to default_agencies so the user
    # can still see other agencies their NAICS appear in.
    agency_result = await db.execute(
        apply_preference_defaults(
            select(
                Opportunity.department,
                func.count().label("count"),
            )
            .where(active, Opportunity.department.is_not(None))
            .group_by(Opportunity.department)
            .order_by(func.count().desc())
            .limit(10),
            user,
            skip_agency=True,
        )
    )
    by_agency = [
        {"name": row[0], "count": row[1]}
        for row in agency_result.all()
    ]

    # By state (top 15)
    state_result = await db.execute(
        _scoped(
            select(
                Opportunity.state,
                func.count().label("count"),
            )
            .where(active, Opportunity.state.is_not(None))
            .group_by(Opportunity.state)
            .order_by(func.count().desc())
            .limit(15)
        )
    )
    by_state = {row[0]: row[1] for row in state_result.all()}

    # By NAICS (top 10) — keep the user's NAICS scope but show every code
    # within it (skip_naics=False is correct here).
    naics_result = await db.execute(
        _scoped(
            select(
                Opportunity.naics_code,
                func.count().label("count"),
            )
            .where(active, Opportunity.naics_code.is_not(None))
            .group_by(Opportunity.naics_code)
            .order_by(func.count().desc())
            .limit(10)
        )
    )
    by_naics = [
        {"code": row[0], "count": row[1]}
        for row in naics_result.all()
    ]

    # By set-aside
    set_aside_result = await db.execute(
        _scoped(
            select(
                Opportunity.set_aside_code,
                func.count().label("count"),
            )
            .where(
                active,
                Opportunity.set_aside_code.is_not(None),
                Opportunity.set_aside_code != "",
            )
            .group_by(Opportunity.set_aside_code)
            .order_by(func.count().desc())
        )
    )
    by_set_aside = {row[0]: row[1] for row in set_aside_result.all()}

    # Weekly trend (last 8 weeks)
    weekly_result = await db.execute(
        _scoped(
            select(
                func.date_trunc("week", Opportunity.posted_date).label("week"),
                func.count().label("count"),
            )
            .where(
                active,
                Opportunity.posted_date >= (date.today() - timedelta(weeks=8)),
            )
            .group_by("week")
            .order_by("week")
        )
    )
    weekly_trend = [
        {"week": row[0].strftime("%Y-%m-%d") if row[0] else "", "count": row[1]}
        for row in weekly_result.all()
    ]

    # Recent opportunities (last 5)
    recent_result = await db.execute(
        _scoped(
            select(Opportunity)
            .options(joinedload(Opportunity.agency))
            .where(active)
            .order_by(Opportunity.posted_date.desc())
            .limit(5)
        )
    )
    recent = recent_result.scalars().unique().all()

    recent_opportunities = [
        {
            "id": str(opp.id),
            "title": opp.title,
            "agency": opp.agency.name if opp.agency else opp.department,
            "naics_code": opp.naics_code,
            "state": opp.state,
            "notice_type": opp.notice_type.value if opp.notice_type else None,
            "set_aside_code": opp.set_aside_code,
            "posted_date": opp.posted_date.isoformat() if opp.posted_date else None,
            "response_deadline": opp.response_deadline.isoformat() if opp.response_deadline else None,
        }
        for opp in recent
    ]

    return {
        "total_opportunities": total,
        "new_this_week": new_this_week,
        "expiring_soon": expiring_soon,
        "saved_count": saved_count,
        "by_notice_type": by_notice_type,
        "by_agency": by_agency,
        "by_state": by_state,
        "by_naics": by_naics,
        "by_set_aside": by_set_aside,
        "weekly_trend": weekly_trend,
        "recent_opportunities": recent_opportunities,
    }

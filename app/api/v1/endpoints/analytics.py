from datetime import date, timedelta

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DBSession
from app.api.v1.helpers import apply_preference_defaults
from app.models.opportunity import NoticeType, Opportunity
from app.models.reference import Agency

router = APIRouter()


@router.get("/agencies")
async def analytics_by_agency(db: DBSession, user: CurrentUser) -> dict:
    """Opportunity breakdown by agency with notice type split."""
    active = Opportunity.is_active.is_(True)

    # All agencies with counts — keep all agencies visible (skip_agency)
    # but still scope by NAICS / notice type defaults.
    result = await db.execute(
        apply_preference_defaults(
            select(
                Opportunity.department,
                func.count().label("total"),
                func.count().filter(Opportunity.notice_type == NoticeType.SOURCES_SOUGHT).label("sources_sought"),
                func.count().filter(Opportunity.notice_type == NoticeType.PRESOLICITATION).label("presolicitation"),
                func.count().filter(Opportunity.notice_type == NoticeType.SOLICITATION).label("solicitation"),
            )
            .where(active, Opportunity.department.is_not(None))
            .group_by(Opportunity.department)
            .order_by(func.count().desc())
            .limit(25),
            user,
            skip_agency=True,
            skip_notice_type=True,
        )
    )

    agencies = [
        {
            "name": row[0],
            "total": row[1],
            "sources_sought": row[2],
            "presolicitation": row[3],
            "solicitation": row[4],
        }
        for row in result.all()
    ]

    # Top agency
    top = agencies[0] if agencies else None

    # Total across all
    total_result = await db.execute(
        apply_preference_defaults(
            select(func.count()).select_from(Opportunity).where(active),
            user,
            skip_agency=True,
            skip_notice_type=True,
        )
    )
    total = total_result.scalar() or 0

    return {
        "agencies": agencies,
        "total_opportunities": total,
        "total_agencies": len(agencies),
        "top_agency": top["name"] if top else None,
    }


@router.get("/naics")
async def analytics_by_naics(db: DBSession, user: CurrentUser) -> dict:
    """Opportunity breakdown by NAICS code."""
    active = Opportunity.is_active.is_(True)

    result = await db.execute(
        apply_preference_defaults(
            select(
                Opportunity.naics_code,
                func.count().label("total"),
                func.count().filter(Opportunity.notice_type == NoticeType.SOURCES_SOUGHT).label("sources_sought"),
                func.count().filter(Opportunity.notice_type == NoticeType.PRESOLICITATION).label("presolicitation"),
                func.count().filter(Opportunity.notice_type == NoticeType.SOLICITATION).label("solicitation"),
            )
            .where(active, Opportunity.naics_code.is_not(None))
            .group_by(Opportunity.naics_code)
            .order_by(func.count().desc())
            .limit(30),
            user,
            skip_notice_type=True,
        )
    )

    codes = [
        {
            "code": row[0],
            "total": row[1],
            "sources_sought": row[2],
            "presolicitation": row[3],
            "solicitation": row[4],
        }
        for row in result.all()
    ]

    # Sector rollup (first 2 digits)
    sector_map: dict[str, int] = {}

    for c in codes:
        sector = c["code"][:2] if c["code"] else "00"
        sector_map[sector] = sector_map.get(sector, 0) + c["total"]

    sectors = [{"sector": k, "count": v} for k, v in sorted(sector_map.items(), key=lambda x: -x[1])]

    unique_result = await db.execute(
        apply_preference_defaults(
            select(func.count(func.distinct(Opportunity.naics_code)))
            .select_from(Opportunity)
            .where(active),
            user,
            skip_notice_type=True,
        )
    )

    return {
        "naics_codes": codes,
        "sectors": sectors,
        "total_unique_naics": unique_result.scalar() or 0,
    }


@router.get("/trends")
async def analytics_trends(
    db: DBSession,
    user: CurrentUser,
    weeks: int = Query(12, ge=4, le=52),
) -> dict:
    """Weekly opportunity trends over time."""
    active = Opportunity.is_active.is_(True)
    start_date = date.today() - timedelta(weeks=weeks)

    # Weekly totals
    weekly_result = await db.execute(
        apply_preference_defaults(
            select(
                func.date_trunc("week", Opportunity.posted_date).label("week"),
                func.count().label("total"),
                func.count().filter(Opportunity.notice_type == NoticeType.SOURCES_SOUGHT).label("sources_sought"),
                func.count().filter(Opportunity.notice_type == NoticeType.PRESOLICITATION).label("presolicitation"),
                func.count().filter(Opportunity.notice_type == NoticeType.SOLICITATION).label("solicitation"),
            )
            .where(active, Opportunity.posted_date >= start_date)
            .group_by("week")
            .order_by("week"),
            user,
            skip_notice_type=True,
        )
    )

    weekly = [
        {
            "week": row[0].strftime("%Y-%m-%d") if row[0] else "",
            "total": row[1],
            "sources_sought": row[2],
            "presolicitation": row[3],
            "solicitation": row[4],
        }
        for row in weekly_result.all()
    ]

    # Daily for last 30 days
    daily_start = date.today() - timedelta(days=30)

    daily_result = await db.execute(
        apply_preference_defaults(
            select(
                Opportunity.posted_date,
                func.count().label("total"),
            )
            .where(active, Opportunity.posted_date >= daily_start)
            .group_by(Opportunity.posted_date)
            .order_by(Opportunity.posted_date),
            user,
            skip_notice_type=True,
        )
    )

    daily = [
        {"date": row[0].isoformat() if row[0] else "", "count": row[1]}
        for row in daily_result.all()
    ]

    # Summary
    total_period = sum(w["total"] for w in weekly)
    avg_per_week = round(total_period / len(weekly)) if weekly else 0

    this_week = weekly[-1]["total"] if weekly else 0
    last_week = weekly[-2]["total"] if len(weekly) >= 2 else 0
    change = round(((this_week - last_week) / last_week) * 100, 1) if last_week > 0 else 0

    return {
        "weekly": weekly,
        "daily": daily,
        "total_period": total_period,
        "avg_per_week": avg_per_week,
        "this_week": this_week,
        "last_week": last_week,
        "week_over_week_change": change,
    }

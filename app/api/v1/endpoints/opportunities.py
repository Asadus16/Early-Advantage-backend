import csv
import io
import math
from uuid import UUID

from fastapi import APIRouter, Body, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import Select, func, select
from sqlalchemy.orm import joinedload

from app.api.deps import CurrentUser, DBSession
from app.api.v1.helpers import apply_preference_defaults, apply_watchlist_filter
from app.models.opportunity import Opportunity, SavedOpportunity
from app.models.reference import Agency
from app.schemas.opportunity import (
    OpportunityListResponse,
    OpportunityResponse,
    SavedOpportunityResponse,
    SaveOpportunityRequest,
)

router = APIRouter()


def _build_opportunity_response(
    opp: Opportunity,
    saved_ids: set[UUID] | None = None,
) -> OpportunityResponse:
    """Convert an Opportunity ORM model to the response schema."""
    return OpportunityResponse(
        id=opp.id,
        title=opp.title,
        solicitation_number=opp.solicitation_number,
        notice_id=opp.notice_id,
        naics_code=opp.naics_code,
        posted_date=opp.posted_date,
        response_deadline=opp.response_deadline,
        agency_name=opp.agency.name if opp.agency else opp.department,
        department=opp.department,
        sub_agency=opp.sub_agency,
        office=opp.office,
        state=opp.state,
        city=opp.city,
        zip_code=opp.zip_code,
        country=opp.country,
        place_of_performance=opp.place_of_performance,
        base_type=opp.base_type,
        notice_type=opp.notice_type.value if opp.notice_type else None,
        set_aside_code=opp.set_aside_code,
        description=opp.description,
        sam_gov_link=opp.sam_gov_link,
        estimated_value=float(opp.estimated_value) if opp.estimated_value else None,
        award_amount=float(opp.award_amount) if opp.award_amount else None,
        award_date=opp.award_date,
        awardee_name=opp.awardee_name,
        contact_name=opp.contact_name,
        contact_phone=opp.contact_phone,
        contact_email=opp.contact_email,
        secondary_contact_name=opp.secondary_contact_name,
        secondary_contact_email=opp.secondary_contact_email,
        is_active=opp.is_active,
        created_at=opp.created_at,
        is_saved=opp.id in saved_ids if saved_ids else False,
    )


def _apply_filters(query: Select, **filters: str | None) -> Select:
    """Apply optional filters to the opportunity query."""
    # Skip notice_type filter when keyword search is active (search across all types)
    if filters.get("notice_type") and not filters.get("keyword"):
        types = [t.strip() for t in filters["notice_type"].split(",")]
        query = query.where(Opportunity.notice_type.in_(types))

    if filters.get("naics_code"):
        query = query.where(Opportunity.naics_code.startswith(filters["naics_code"]))

    if filters.get("state"):
        query = query.where(Opportunity.state == filters["state"].upper())

    if filters.get("set_aside"):
        codes = [c.strip() for c in filters["set_aside"].split(",")]
        query = query.where(Opportunity.set_aside_code.in_(codes))

    if filters.get("agency"):
        # Escape LIKE wildcards in user input
        safe = filters["agency"].replace("%", "\\%").replace("_", "\\_")
        query = query.where(Opportunity.department.ilike(f"%{safe}%"))

    if filters.get("keyword"):
        safe = filters["keyword"].replace("%", "\\%").replace("_", "\\_")
        from sqlalchemy import or_
        query = query.where(
            or_(
                Opportunity.title.ilike(f"%{safe}%"),
                Opportunity.solicitation_number.ilike(f"%{safe}%"),
            )
        )

    return query


# ── Static routes MUST come before /{opportunity_id} ──

@router.get("", response_model=OpportunityListResponse)
async def list_opportunities(
    db: DBSession,
    user: CurrentUser,
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    notice_type: str | None = Query(None),
    naics_code: str | None = Query(None),
    state: str | None = Query(None),
    set_aside: str | None = Query(None),
    agency: str | None = Query(None),
    keyword: str | None = Query(None),
    active_only: bool = Query(True),
) -> OpportunityListResponse:
    """List opportunities with filters and pagination."""
    query = select(Opportunity).options(joinedload(Opportunity.agency))

    if active_only:
        query = query.where(Opportunity.is_active.is_(True))

    # Apply onboarding/preference defaults when the caller did not specify
    # an explicit filter for a given field. Keyword search bypasses notice_type.
    query = apply_preference_defaults(
        query,
        user,
        skip_naics=bool(naics_code),
        skip_agency=bool(agency),
        skip_notice_type=bool(notice_type) or bool(keyword),
    )

    # Apply NAICS watchlist filter if enabled and no explicit naics filter
    if not naics_code:
        query = await apply_watchlist_filter(query, user, db)

    query = _apply_filters(
        query,
        notice_type=notice_type,
        naics_code=naics_code,
        state=state,
        set_aside=set_aside,
        agency=agency,
        keyword=keyword,
    )

    count_query = select(func.count()).select_from(query.subquery())
    total = (await db.execute(count_query)).scalar() or 0

    query = query.order_by(Opportunity.posted_date.desc()).offset(
        (page - 1) * per_page
    ).limit(per_page)

    result = await db.execute(query)
    opportunities = result.scalars().unique().all()

    page_ids = [opp.id for opp in opportunities]

    saved_result = await db.execute(
        select(SavedOpportunity.opportunity_id).where(
            SavedOpportunity.user_id == user.id,
            SavedOpportunity.opportunity_id.in_(page_ids),
        )
    )
    saved_ids = {row[0] for row in saved_result.all()}

    return OpportunityListResponse(
        items=[_build_opportunity_response(opp, saved_ids) for opp in opportunities],
        total=total,
        page=page,
        per_page=per_page,
        pages=math.ceil(total / per_page) if total > 0 else 0,
    )


@router.get("/saved/list", response_model=list[SavedOpportunityResponse])
async def list_saved_opportunities(
    db: DBSession,
    user: CurrentUser,
) -> list[SavedOpportunityResponse]:
    """List all saved opportunities for the current user."""
    result = await db.execute(
        select(SavedOpportunity)
        .options(joinedload(SavedOpportunity.opportunity).joinedload(Opportunity.agency))
        .where(SavedOpportunity.user_id == user.id)
        .order_by(SavedOpportunity.created_at.desc())
    )
    saved_list = result.scalars().unique().all()
    saved_ids = {s.opportunity_id for s in saved_list}

    return [
        SavedOpportunityResponse(
            id=s.id,
            opportunity_id=s.opportunity_id,
            notes=s.notes,
            created_at=s.created_at,
            opportunity=_build_opportunity_response(s.opportunity, saved_ids),
        )
        for s in saved_list
    ]


# ── Dynamic routes with {opportunity_id} ──

@router.get("/{opportunity_id}")
async def get_opportunity(
    opportunity_id: UUID,
    db: DBSession,
    user: CurrentUser,
) -> dict:
    """Get a single opportunity with full SAM.gov raw data."""
    result = await db.execute(
        select(Opportunity)
        .options(joinedload(Opportunity.agency))
        .where(Opportunity.id == opportunity_id)
    )
    opp = result.scalar_one_or_none()

    if opp is None:
        raise HTTPException(status_code=404, detail="Opportunity not found.")

    saved_result = await db.execute(
        select(SavedOpportunity.id).where(
            SavedOpportunity.user_id == user.id,
            SavedOpportunity.opportunity_id == opportunity_id,
        )
    )
    is_saved = saved_result.scalar_one_or_none() is not None

    base = _build_opportunity_response(opp, {opportunity_id} if is_saved else set())
    raw = opp.raw_data or {}

    return {
        **base.model_dump(),
        "raw": {
            "full_parent_path": raw.get("fullParentPathName"),
            "organization_type": raw.get("organizationType"),
            "base_type": raw.get("baseType"),
            "archive_type": raw.get("archiveType"),
            "archive_date": raw.get("archiveDate"),
            "classification_code": raw.get("classificationCode"),
            "naics_codes": raw.get("naicsCodes", []),
            "type_of_set_aside_description": raw.get("typeOfSetAsideDescription"),
            "office_address": raw.get("officeAddress"),
            "place_of_performance": raw.get("placeOfPerformance"),
            "point_of_contact": raw.get("pointOfContact", []),
            "resource_links": raw.get("resourceLinks", []),
            "additional_info_link": raw.get("additionalInfoLink"),
            "description_url": raw.get("description"),
            "ui_link": raw.get("uiLink"),
            "award": raw.get("award"),
        },
    }


@router.get("/{opportunity_id}/description")
async def get_opportunity_description(
    opportunity_id: UUID,
    db: DBSession,
    user: CurrentUser,
) -> dict:
    """
    Fetch the full HTML description from SAM.gov.
    Caches it in the opportunity's description field after first fetch.
    """
    result = await db.execute(
        select(Opportunity).where(Opportunity.id == opportunity_id)
    )
    opp = result.scalar_one_or_none()

    if opp is None:
        raise HTTPException(status_code=404, detail="Opportunity not found.")

    # If we already have a cached HTML description (not a URL), return it
    if opp.description and not opp.description.startswith("http"):
        return {"description": opp.description}

    # Fetch from SAM.gov using the shared client
    notice_id = opp.notice_id
    if not notice_id:
        return {"description": None}

    try:
        from app.services.sam_gov_client import fetch_opportunity_description

        html_content = await fetch_opportunity_description(notice_id)

        # Cache it in DB so we don't hit SAM.gov again
        if html_content:
            opp.description = html_content
            await db.commit()

        return {"description": html_content}

    except Exception:
        return {"description": None}


@router.post("/{opportunity_id}/save", status_code=201)
async def save_opportunity(
    opportunity_id: UUID,
    db: DBSession,
    user: CurrentUser,
    payload: SaveOpportunityRequest | None = None,
) -> dict[str, str]:
    """Save/bookmark an opportunity."""
    opp_result = await db.execute(
        select(Opportunity.id).where(Opportunity.id == opportunity_id)
    )

    if opp_result.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Opportunity not found.")

    existing = await db.execute(
        select(SavedOpportunity).where(
            SavedOpportunity.user_id == user.id,
            SavedOpportunity.opportunity_id == opportunity_id,
        )
    )

    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="Already saved.")

    body = payload or SaveOpportunityRequest()

    saved = SavedOpportunity(
        user_id=user.id,
        opportunity_id=opportunity_id,
        notes=body.notes,
    )

    db.add(saved)
    await db.commit()

    return {"detail": "Opportunity saved."}


@router.delete("/{opportunity_id}/save", status_code=200)
async def unsave_opportunity(
    opportunity_id: UUID,
    db: DBSession,
    user: CurrentUser,
) -> dict[str, str]:
    """Remove a saved/bookmarked opportunity."""
    result = await db.execute(
        select(SavedOpportunity).where(
            SavedOpportunity.user_id == user.id,
            SavedOpportunity.opportunity_id == opportunity_id,
        )
    )
    saved = result.scalar_one_or_none()

    if saved is None:
        raise HTTPException(status_code=404, detail="Not in saved list.")

    await db.delete(saved)
    await db.commit()

    return {"detail": "Opportunity removed from saved."}


# ── Export ──

EXPORT_COLUMNS: list[tuple[str, str]] = [
    ("title", "Title"),
    ("solicitation_number", "Solicitation Number"),
    ("notice_id", "Notice ID"),
    ("notice_type", "Notice Type"),
    ("naics_code", "NAICS Code"),
    ("set_aside_code", "Set-Aside"),
    ("department", "Department"),
    ("sub_agency", "Sub-Agency"),
    ("office", "Office"),
    ("state", "State"),
    ("city", "City"),
    ("zip_code", "ZIP"),
    ("place_of_performance", "Place of Performance"),
    ("posted_date", "Posted Date"),
    ("response_deadline", "Response Deadline"),
    ("estimated_value", "Estimated Value"),
    ("award_amount", "Award Amount"),
    ("award_date", "Award Date"),
    ("awardee_name", "Awardee"),
    ("contact_name", "Contact Name"),
    ("contact_email", "Contact Email"),
    ("contact_phone", "Contact Phone"),
    ("sam_gov_link", "SAM.gov Link"),
    ("description", "Description"),
]


def _row_for_export(opp: Opportunity) -> dict[str, str]:
    """Flatten an Opportunity into a dict suitable for CSV/XLSX export."""
    return {
        "title": opp.title or "",
        "solicitation_number": opp.solicitation_number or "",
        "notice_id": opp.notice_id or "",
        "notice_type": opp.notice_type.value if opp.notice_type else "",
        "naics_code": opp.naics_code or "",
        "set_aside_code": opp.set_aside_code or "",
        "department": opp.department or "",
        "sub_agency": opp.sub_agency or "",
        "office": opp.office or "",
        "state": opp.state or "",
        "city": opp.city or "",
        "zip_code": opp.zip_code or "",
        "place_of_performance": opp.place_of_performance or "",
        "posted_date": opp.posted_date.isoformat() if opp.posted_date else "",
        "response_deadline": opp.response_deadline.isoformat() if opp.response_deadline else "",
        "estimated_value": str(opp.estimated_value) if opp.estimated_value else "",
        "award_amount": str(opp.award_amount) if opp.award_amount else "",
        "award_date": opp.award_date.isoformat() if opp.award_date else "",
        "awardee_name": opp.awardee_name or "",
        "contact_name": opp.contact_name or "",
        "contact_email": opp.contact_email or "",
        "contact_phone": opp.contact_phone or "",
        "sam_gov_link": opp.sam_gov_link or "",
        "description": (opp.description or "")[:32000],
    }


@router.post("/export")
async def export_opportunities(
    db: DBSession,
    user: CurrentUser,
    payload: dict = Body(...),
) -> StreamingResponse:
    """
    Export selected opportunities to CSV or XLSX.

    Body: { "ids": ["uuid", ...], "format": "csv" | "xlsx" }
    """
    raw_ids = payload.get("ids") or []
    fmt = (payload.get("format") or "csv").lower()

    if fmt not in ("csv", "xlsx"):
        raise HTTPException(status_code=400, detail="Format must be 'csv' or 'xlsx'.")

    if not raw_ids:
        raise HTTPException(status_code=400, detail="At least one opportunity id is required.")

    try:
        ids = [UUID(str(i)) for i in raw_ids]
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid opportunity id format.")

    result = await db.execute(
        select(Opportunity)
        .options(joinedload(Opportunity.agency))
        .where(Opportunity.id.in_(ids))
    )
    opportunities = result.scalars().unique().all()

    if not opportunities:
        raise HTTPException(status_code=404, detail="No opportunities found for the given ids.")

    # Preserve the order the client requested
    by_id = {opp.id: opp for opp in opportunities}
    ordered = [by_id[i] for i in ids if i in by_id]

    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([label for _, label in EXPORT_COLUMNS])
        for opp in ordered:
            row = _row_for_export(opp)
            writer.writerow([row[key] for key, _ in EXPORT_COLUMNS])

        buf.seek(0)
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="opportunities.csv"'},
        )

    # xlsx
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Opportunities"

    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="7367F0")
    wrap = Alignment(wrap_text=True, vertical="top")

    headers = [label for _, label in EXPORT_COLUMNS]
    ws.append(headers)
    for col_idx, _ in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx)
        cell.font = header_font
        cell.fill = header_fill

    for opp in ordered:
        row = _row_for_export(opp)
        ws.append([row[key] for key, _ in EXPORT_COLUMNS])

    # Sensible default widths
    widths = {"Title": 50, "Description": 60, "SAM.gov Link": 40, "Department": 35}
    for col_idx, label in enumerate(headers, start=1):
        ws.column_dimensions[ws.cell(row=1, column=col_idx).column_letter].width = widths.get(label, 18)

    for row_cells in ws.iter_rows(min_row=2):
        for cell in row_cells:
            cell.alignment = wrap

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)

    return StreamingResponse(
        iter([out.getvalue()]),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="opportunities.xlsx"'},
    )

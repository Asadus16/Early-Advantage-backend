from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel


class OpportunityResponse(BaseModel):
    id: UUID
    title: str
    solicitation_number: str | None
    notice_id: str | None
    naics_code: str | None
    posted_date: date | None
    response_deadline: datetime | None
    agency_name: str | None
    department: str | None
    sub_agency: str | None
    office: str | None
    state: str | None
    city: str | None
    zip_code: str | None
    country: str
    place_of_performance: str | None
    base_type: str | None
    notice_type: str | None
    set_aside_code: str | None
    description: str | None
    sam_gov_link: str | None
    estimated_value: float | None
    award_amount: float | None
    award_date: date | None
    awardee_name: str | None
    contact_name: str | None
    contact_phone: str | None
    contact_email: str | None
    secondary_contact_name: str | None
    secondary_contact_email: str | None
    is_active: bool
    created_at: datetime
    is_saved: bool = False


class OpportunityListResponse(BaseModel):
    items: list[OpportunityResponse]
    total: int
    page: int
    per_page: int
    pages: int


class SaveOpportunityRequest(BaseModel):
    notes: str | None = None


class SavedOpportunityResponse(BaseModel):
    id: UUID
    opportunity_id: UUID
    notes: str | None
    created_at: datetime
    opportunity: OpportunityResponse

    model_config = {"from_attributes": True}

from pydantic import BaseModel, Field


class OnboardingData(BaseModel):
    # Section 1 — Quick Profile
    company_name: str = Field(min_length=1, max_length=255)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    role_title: str | None = Field(default=None, max_length=100)

    # Section 2 — Opportunity Targeting
    naics_codes: list[str] = Field(default_factory=list, max_length=10)
    work_categories: list[str] = Field(default_factory=list)
    work_categories_other: str | None = Field(default=None, max_length=255)
    notice_types: list[str] = Field(default_factory=list)

    # Section 3 — Agency Focus
    target_agencies: list[str] = Field(default_factory=list)
    target_agencies_other: str | None = Field(default=None, max_length=255)
    federal_relationship: str | None = Field(default=None)

    # Section 4 — Readiness Level
    readiness_stage: str | None = Field(default=None)
    readiness_assets: list[str] = Field(default_factory=list)

    # Section 5 — Biggest Challenge
    challenges: list[str] = Field(default_factory=list, max_length=2)

    # Section 6 — Success Outcome
    contract_vehicles: str | None = Field(default=None, max_length=500)
    wants_pursuit_support: str | None = Field(default=None)


class OnboardingResponse(BaseModel):
    onboarding: OnboardingData | None
    onboarding_completed: bool

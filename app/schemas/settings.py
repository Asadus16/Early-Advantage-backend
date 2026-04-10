from pydantic import BaseModel, EmailStr, Field


class PreferencesUpdate(BaseModel):
    email_digest: bool | None = None
    digest_frequency: str | None = Field(None, pattern="^(daily|weekly|never)$")
    notify_new_matches: bool | None = None
    notify_deadline_reminders: bool | None = None
    default_notice_types: list[str] | None = None
    default_set_asides: list[str] | None = None
    default_state: str | None = None
    default_naics_codes: list[str] | None = None
    default_agencies: list[str] | None = None
    naics_filter_mode: str | None = Field(None, pattern="^(all|watchlist)$")
    alerts_enabled: bool | None = None
    alert_naics_codes: list[str] | None = None
    alert_agencies: list[str] | None = None
    alert_notice_types: list[str] | None = None


class PreferencesResponse(BaseModel):
    email_digest: bool
    digest_frequency: str
    notify_new_matches: bool
    notify_deadline_reminders: bool
    default_notice_types: list[str]
    default_set_asides: list[str]
    default_state: str | None
    default_naics_codes: list[str] = []
    default_agencies: list[str] = []
    naics_filter_mode: str
    alerts_enabled: bool = True
    alert_naics_codes: list[str] = []
    alert_agencies: list[str] = []
    alert_notice_types: list[str] = []


class ProfileUpdate(BaseModel):
    first_name: str | None = Field(None, min_length=1, max_length=100)
    last_name: str | None = Field(None, min_length=1, max_length=100)
    company_name: str | None = Field(None, max_length=255)
    phone: str | None = Field(None, max_length=20)


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)
    confirm_password: str

    def validate_passwords_match(self) -> bool:
        return self.new_password == self.confirm_password


class WatchlistItem(BaseModel):
    naics_code: str = Field(min_length=2, max_length=10)


class WatchlistResponse(BaseModel):
    naics_codes: list[str]
    total: int

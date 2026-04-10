from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # Application
    app_name: str = "Early Advantage API"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"

    # Database
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/early_advantage"

    # Auth
    secret_key: str = "change-me-in-production"
    access_token_expire_minutes: int = 60 * 24  # 24 hours
    algorithm: str = "HS256"

    # SAM.gov
    sam_gov_api_key: str = ""
    sam_gov_base_url: str = "https://api.sam.gov/opportunities/v2"

    # CRM — GoHighLevel
    ghl_base_url: str = "https://rest.gohighlevel.com/v1"

    # CRM — HubSpot
    hubspot_base_url: str = "https://api.hubapi.com"

    # CORS (comma-separated in .env, e.g. "http://localhost:3000,http://localhost:3001")
    cors_origins: str = "http://localhost:3000"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()

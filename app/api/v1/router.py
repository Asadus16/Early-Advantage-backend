from fastapi import APIRouter

from app.api.v1.endpoints import alerts, analytics, auth, dashboard, integrations, onboarding, opportunities, settings, sync

router = APIRouter()

router.include_router(auth.router, prefix="/auth", tags=["Authentication"])
router.include_router(opportunities.router, prefix="/opportunities", tags=["Opportunities"])
router.include_router(dashboard.router, prefix="/dashboard", tags=["Dashboard"])
router.include_router(sync.router, prefix="/sync", tags=["Sync"])
router.include_router(analytics.router, prefix="/analytics", tags=["Analytics"])
router.include_router(settings.router, prefix="/settings", tags=["Settings"])
router.include_router(integrations.router, prefix="/integrations", tags=["Integrations"])
router.include_router(onboarding.router, prefix="/onboarding", tags=["Onboarding"])
router.include_router(alerts.router, prefix="/alerts", tags=["Alerts"])

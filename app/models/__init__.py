# Import all models so SQLAlchemy can resolve relationships
from app.models.user import User  # noqa: F401
from app.models.naics import NaicsCode, UserNaicsWatchlist  # noqa: F401
from app.models.opportunity import Opportunity, SavedOpportunity  # noqa: F401
from app.models.crm import CrmIntegration, CrmExportLog  # noqa: F401
from app.models.alert import Alert  # noqa: F401
from app.models.email_digest import EmailDigest  # noqa: F401
from app.models.sync_log import SyncLog  # noqa: F401
from app.models.reference import Agency  # noqa: F401

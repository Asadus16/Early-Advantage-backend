import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, Enum, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AgencyType(str, enum.Enum):
    FEDERAL = "federal"
    DEFENSE = "defense"
    CIVILIAN = "civilian"
    INDEPENDENT = "independent"


class Agency(Base):
    __tablename__ = "agencies"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False, index=True
    )
    abbreviation: Mapped[str | None] = mapped_column(String(20), index=True)
    department: Mapped[str | None] = mapped_column(String(255), index=True)
    agency_type: Mapped[AgencyType | None] = mapped_column(
        Enum(AgencyType, name="agency_type")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

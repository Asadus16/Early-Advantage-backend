import enum
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class NoticeType(str, enum.Enum):
    PRESOLICITATION = "presolicitation"
    SOLICITATION = "solicitation"
    COMBINED_SYNOPSIS = "combined_synopsis"
    AWARD_NOTICE = "award_notice"
    SOURCES_SOUGHT = "sources_sought"
    SPECIAL_NOTICE = "special_notice"
    INTENT_TO_BUNDLE = "intent_to_bundle"
    SALE_OF_SURPLUS = "sale_of_surplus"
    FAIR_OPPORTUNITY = "fair_opportunity"


class Opportunity(Base):
    __tablename__ = "opportunities"
    __table_args__ = (
        Index("ix_opportunities_state_naics", "state", "naics_code"),
        Index("ix_opportunities_agency_notice", "agency_id", "notice_type"),
        Index("ix_opportunities_posted_active", "posted_date", "is_active"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    solicitation_number: Mapped[str | None] = mapped_column(
        String(100), index=True
    )
    notice_id: Mapped[str | None] = mapped_column(String(100), index=True)
    naics_code: Mapped[str | None] = mapped_column(
        String(10), index=True
    )
    posted_date: Mapped[date | None] = mapped_column(Date, index=True)
    response_deadline: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True
    )
    archive_date: Mapped[date | None] = mapped_column(Date)
    agency_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agencies.id"), index=True
    )
    department: Mapped[str | None] = mapped_column(String(255), index=True)
    sub_agency: Mapped[str | None] = mapped_column(String(255))
    office: Mapped[str | None] = mapped_column(String(255))
    state: Mapped[str | None] = mapped_column(String(2), index=True)
    city: Mapped[str | None] = mapped_column(String(100))
    zip_code: Mapped[str | None] = mapped_column(String(10))
    country: Mapped[str] = mapped_column(String(3), default="USA")
    place_of_performance: Mapped[str | None] = mapped_column(Text)
    base_type: Mapped[str | None] = mapped_column(String(50))
    notice_type: Mapped[NoticeType | None] = mapped_column(
        Enum(NoticeType, name="notice_type"), index=True
    )
    set_aside_code: Mapped[str | None] = mapped_column(String(20), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    sam_gov_link: Mapped[str | None] = mapped_column(Text)
    estimated_value: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    award_amount: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    award_date: Mapped[date | None] = mapped_column(Date)
    awardee_name: Mapped[str | None] = mapped_column(String(255))
    contact_name: Mapped[str | None] = mapped_column(String(255))
    contact_phone: Mapped[str | None] = mapped_column(String(50))
    contact_email: Mapped[str | None] = mapped_column(String(255))
    secondary_contact_name: Mapped[str | None] = mapped_column(String(255))
    secondary_contact_email: Mapped[str | None] = mapped_column(String(255))
    week_label: Mapped[str | None] = mapped_column(String(50))
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False, index=True
    )
    raw_data: Mapped[dict | None] = mapped_column(JSONB)
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    agency = relationship("Agency")
    saved_by = relationship("SavedOpportunity", back_populates="opportunity", cascade="all, delete-orphan")
    alerts = relationship("Alert", back_populates="opportunity", cascade="all, delete-orphan")


class SavedOpportunity(Base):
    __tablename__ = "saved_opportunities"
    __table_args__ = (
        UniqueConstraint("user_id", "opportunity_id", name="uq_user_opportunity"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    opportunity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="CASCADE"),
        nullable=False,
    )
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    user = relationship("User", back_populates="saved_opportunities")
    opportunity = relationship("Opportunity", back_populates="saved_by")

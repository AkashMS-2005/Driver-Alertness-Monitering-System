"""TollContact model — registered toll plaza and highway emergency response contacts.

Each record represents an authorized emergency contact (toll plaza, highway patrol
post, or emergency response centre) that can receive SMS alerts.

GPS-based contact selection:
  If a vehicle's GPS coordinates are available, the nearest *active* contact
  is selected using Haversine distance. If GPS is unavailable, the system
  falls back to the configured default contact (is_default=True).

Production note:
  Do NOT populate this table with unverified phone numbers. Only use numbers
  that belong to actual authorized recipients who have consented to receive
  automated SMS alerts. Verify numbers before enabling real SMS delivery.
"""

import uuid
from datetime import datetime, timezone
# pyrefly: ignore [missing-import]
from sqlalchemy import String, DateTime, Float, Boolean, Text
# pyrefly: ignore [missing-import]
from sqlalchemy.orm import Mapped, mapped_column
from app.db.database import Base


class TollContact(Base):
    """Toll plaza / highway emergency response contact."""

    __tablename__ = "toll_contacts"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )

    # Display information
    name: Mapped[str] = mapped_column(
        String(200), nullable=False
    )  # e.g. "Nelamangala Toll Plaza"

    highway: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )  # e.g. "NH-48"

    location_description: Mapped[str | None] = mapped_column(
        String(300), nullable=True
    )  # e.g. "NH-48, km 27, Nelamangala, Karnataka"

    km_marker: Mapped[float | None] = mapped_column(
        Float, nullable=True
    )  # kilometre marker on highway, if known

    # Contact details
    phone_number: Mapped[str] = mapped_column(
        String(30), nullable=False
    )  # E.164 format recommended: +91XXXXXXXXXX

    # GPS coordinates (for distance-based selection)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Status
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )  # Only active contacts receive SMS alerts

    is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )  # Fallback when GPS is unavailable or no nearest contact found

    is_test_contact: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )  # If True, used only in test-mode; never receives real alerts

    notes: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )  # Internal admin notes

    # Audit
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

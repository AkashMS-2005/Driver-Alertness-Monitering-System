"""SafetyEvent model — records each safety-related event during a trip."""

import uuid
from datetime import datetime, timezone
from sqlalchemy import String, DateTime, ForeignKey, Text, Float
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.database import Base


class SafetyEvent(Base):
    __tablename__ = "safety_events"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    trip_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("trips.id", ondelete="SET NULL"), nullable=True
    )
    vehicle_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True
    )
    event_type: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # DROWSY_WARNING, MICROSLEEP_ALERT, AWAKE_RECOVERY, etc.
    risk_level: Mapped[str] = mapped_column(
        String(20), nullable=False
    )  # SAFE, WARNING, HIGH_RISK, CRITICAL, LOW, MEDIUM, HIGH
    driver_status: Mapped[str] = mapped_column(
        String(30), nullable=False
    )  # Alert, Drowsy, Fatigued, Distracted, Critical, Normal, Microsleep
    distraction_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="Normal"
    )
    prev_state: Mapped[str | None] = mapped_column(String(50), nullable=True)
    new_state: Mapped[str | None] = mapped_column(String(50), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    fatigue_level: Mapped[int | None] = mapped_column(nullable=True)  # 0-100 smoothed
    ear: Mapped[float | None] = mapped_column(Float, nullable=True)
    mar: Mapped[float | None] = mapped_column(Float, nullable=True)
    perclos: Mapped[float | None] = mapped_column(Float, nullable=True)
    speed_kmh: Mapped[float | None] = mapped_column(Float, nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    # Relationships
    trip = relationship("Trip", back_populates="safety_events")
    vehicle = relationship("Vehicle", back_populates="safety_events")

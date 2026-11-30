"""Pydantic schemas for SafetyEvent."""

from datetime import datetime
from pydantic import BaseModel


from typing import Optional


class SafetyEventCreate(BaseModel):
    """Schema for creating a safety event via API."""
    vehicle_id: Optional[str] = None
    trip_id: Optional[str] = None
    event_type: str
    risk_level: str
    driver_status: str
    distraction_status: Optional[str] = "Normal"
    prev_state: Optional[str] = None
    new_state: Optional[str] = None
    description: Optional[str] = None
    fatigue_level: Optional[int] = None
    ear: Optional[float] = None
    mar: Optional[float] = None
    perclos: Optional[float] = None
    speed_kmh: Optional[float] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    timestamp: Optional[datetime] = None


class SafetyEventResponse(BaseModel):
    """Schema for safety event API responses."""
    id: str
    trip_id: str | None = None
    vehicle_id: str | None = None
    event_type: str
    risk_level: str
    driver_status: str
    distraction_status: str
    prev_state: str | None = None
    new_state: str | None = None
    description: str | None = None
    fatigue_level: int | None = None  # 0-100, smoothed human-meaningful value
    ear: float | None = None
    mar: float | None = None
    perclos: float | None = None
    speed_kmh: float | None = None
    latitude: float | None = None
    longitude: float | None = None
    timestamp: datetime

    model_config = {"from_attributes": True}


class SafetyStatusSnapshot(BaseModel):
    """Current safety status snapshot pushed via WebSocket — no raw CV metrics."""
    vehicle_id: str
    driver_status: str        # Alert, Drowsy, Fatigued, Distracted, Critical
    risk_level: str           # SAFE, WARNING, HIGH_RISK, CRITICAL
    safety_state: str         # Full state machine state
    fatigue_level: int        # 0-100 smoothed
    distraction_status: str   # Normal, Mild, Significant, Severe
    alert_message: str | None = None
    speed_kmh: float | None = None
    timestamp: datetime

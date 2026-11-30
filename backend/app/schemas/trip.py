"""Pydantic schemas for Trip."""

from datetime import datetime
from typing import Optional, Any
from pydantic import BaseModel, Field, field_validator


class TripCreate(BaseModel):
    """Schema for starting a new trip."""
    vehicle_id: str
    trip_name: Optional[str] = None
    source: Optional[str] = None
    destination: Optional[str] = None
    intermediate_stops: Optional[str] = None
    start_latitude: Optional[float] = None
    start_longitude: Optional[float] = None

    @field_validator("start_latitude")
    @classmethod
    def validate_latitude(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and not (-90.0 <= v <= 90.0):
            raise ValueError("Latitude must be between -90 and 90 degrees")
        return v

    @field_validator("start_longitude")
    @classmethod
    def validate_longitude(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and not (-180.0 <= v <= 180.0):
            raise ValueError("Longitude must be between -180 and 180 degrees")
        return v


class TripEnd(BaseModel):
    """Schema for ending a trip."""
    end_latitude: Optional[float] = None
    end_longitude: Optional[float] = None


class TripResponse(BaseModel):
    """Schema for trip API responses."""
    id: str
    vehicle_id: str
    trip_name: Optional[str] = None
    source: Optional[str] = None
    destination: Optional[str] = None
    intermediate_stops: Optional[str] = None
    status: str
    start_time: datetime
    end_time: Optional[datetime] = None
    start_latitude: Optional[float] = None
    start_longitude: Optional[float] = None
    end_latitude: Optional[float] = None
    end_longitude: Optional[float] = None
    distance_km: Optional[float] = None
    duration_seconds: Optional[int] = None
    safety_events_count: Optional[int] = 0
    drowsy_count: Optional[int] = 0
    microsleep_count: Optional[int] = 0
    awake_count: Optional[int] = 0

    model_config = {"from_attributes": True}


class TripSummaryResponse(BaseModel):
    """Schema for full trip summary."""
    id: str
    vehicle_id: str
    trip_name: Optional[str] = None
    source: Optional[str] = None
    destination: Optional[str] = None
    intermediate_stops: Optional[str] = None
    status: str
    start_time: str
    end_time: Optional[str] = None
    duration_seconds: int
    distance_km: float
    start_latitude: Optional[float] = None
    start_longitude: Optional[float] = None
    end_latitude: Optional[float] = None
    end_longitude: Optional[float] = None
    waypoints_count: int
    safety_events_count: int
    drowsy_count: int = 0
    microsleep_count: int = 0
    awake_count: int = 0
    emergency_events_count: int
    safety_events: list[dict[str, Any]] = Field(default_factory=list)
    emergency_events: list[dict[str, Any]] = Field(default_factory=list)

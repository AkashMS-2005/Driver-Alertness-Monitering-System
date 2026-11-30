"""Location routes — GPS position storage and retrieval."""

from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel, field_validator

from app.db.database import get_db
from app.models.location import Location
from app.services.trip_service import TripService

router = APIRouter()


# ---------- Pydantic schemas ----------

class LocationCreate(BaseModel):
    vehicle_id: str
    trip_id: Optional[str] = None
    latitude: float
    longitude: float
    speed_kmh: Optional[float] = 0.0
    heading: Optional[float] = None
    accuracy: Optional[float] = None

    @field_validator("latitude")
    @classmethod
    def validate_latitude(cls, v: float) -> float:
        if v < -90.0 or v > 90.0:
            raise ValueError("Latitude must be between -90 and 90 degrees")
        return v

    @field_validator("longitude")
    @classmethod
    def validate_longitude(cls, v: float) -> float:
        if v < -180.0 or v > 180.0:
            raise ValueError("Longitude must be between -180 and 180 degrees")
        return v


class LocationResponse(BaseModel):
    id: str
    vehicle_id: str
    trip_id: Optional[str] = None
    latitude: float
    longitude: float
    speed_kmh: float
    heading: Optional[float] = None
    timestamp: datetime
    model_config = {"from_attributes": True}


# ---------- Endpoints ----------

@router.post("/", response_model=LocationResponse, status_code=201)
async def store_location(payload: LocationCreate, db: AsyncSession = Depends(get_db)):
    """Store a new GPS position for a vehicle and update trip distance."""
    loc = await TripService.record_location(
        vehicle_id=payload.vehicle_id,
        trip_id=payload.trip_id,
        latitude=payload.latitude,
        longitude=payload.longitude,
        speed_kmh=payload.speed_kmh,
        heading=payload.heading,
        accuracy=payload.accuracy,
        db=db,
    )
    return loc


@router.get("/vehicle/{vehicle_id}/latest", response_model=Optional[LocationResponse])
async def get_latest_location(vehicle_id: str, db: AsyncSession = Depends(get_db)):
    """Get the most recent GPS fix for a vehicle. Returns null if none recorded."""
    result = await db.execute(
        select(Location)
        .where(Location.vehicle_id == vehicle_id)
        .order_by(Location.timestamp.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


@router.get("/trip/{trip_id}", response_model=list[LocationResponse])
async def get_trip_locations(
    trip_id: str,
    limit: int = 500,
    db: AsyncSession = Depends(get_db),
):
    """Get location history for a trip (ordered oldest → newest for map polyline rendering)."""
    result = await db.execute(
        select(Location)
        .where(Location.trip_id == trip_id)
        .order_by(Location.timestamp.asc())
        .limit(limit)
    )
    return list(result.scalars().all())


class DemoLocationUpdate(BaseModel):
    latitude: float
    longitude: float
    speed_kmh: float = 0.0

    @field_validator("latitude")
    @classmethod
    def validate_latitude(cls, v: float) -> float:
        if v < -90.0 or v > 90.0:
            raise ValueError("Latitude must be between -90 and 90 degrees")
        return v

    @field_validator("longitude")
    @classmethod
    def validate_longitude(cls, v: float) -> float:
        if v < -180.0 or v > 180.0:
            raise ValueError("Longitude must be between -180 and 180 degrees")
        return v


@router.post("/demo", response_model=LocationResponse)
async def update_demo_location(
    payload: DemoLocationUpdate, db: AsyncSession = Depends(get_db)
):
    """[DEV] Push a GPS fix for the default vehicle."""
    from app.models.vehicle import Vehicle
    from app.models.trip import Trip

    veh_result = await db.execute(select(Vehicle).limit(1))
    vehicle = veh_result.scalar_one_or_none()
    if not vehicle:
        raise HTTPException(status_code=404, detail="No vehicle registered in the system yet")

    trip_result = await db.execute(
        select(Trip)
        .where(Trip.vehicle_id == vehicle.id, Trip.status == "ACTIVE")
        .limit(1)
    )
    trip = trip_result.scalar_one_or_none()

    loc = await TripService.record_location(
        vehicle_id=vehicle.id,
        trip_id=trip.id if trip else None,
        latitude=payload.latitude,
        longitude=payload.longitude,
        speed_kmh=payload.speed_kmh,
        heading=None,
        accuracy=None,
        db=db,
    )
    return loc


# In-memory reverse-geocode cache (key: round(lat, 3), round(lon, 3))
_GEOCODE_CACHE: dict[tuple[float, float], str] = {}


@router.get("/reverse-geocode")
async def reverse_geocode_location(latitude: float, longitude: float):
    """Convert coordinates into human-readable place name via Nominatim with caching."""
    import urllib.request
    import json

    cache_key = (round(latitude, 3), round(longitude, 3))
    if cache_key in _GEOCODE_CACHE:
        return {"place_name": _GEOCODE_CACHE[cache_key], "latitude": latitude, "longitude": longitude}

    # Format fallback
    default_name = f"{latitude:.4f}, {longitude:.4f}"
    try:
        url = f"https://nominatim.openstreetmap.org/reverse?format=json&lat={latitude}&lon={longitude}&zoom=14&addressdetails=1"
        req = urllib.request.Request(url, headers={"User-Agent": "SmartDriveGuardian/1.0 (academic-project)"})
        # Use asyncio thread to not block
        import asyncio
        def _fetch():
            with urllib.request.urlopen(req, timeout=3.5) as resp:
                return json.loads(resp.read().decode("utf-8"))

        data = await asyncio.to_thread(_fetch)
        addr = data.get("address", {})
        parts = []
        for key in ["suburb", "town", "city_district", "city", "village", "county", "state_district", "state"]:
            val = addr.get(key)
            if val and val not in parts:
                parts.append(val)
        
        if parts:
            # Take up to 3 descriptive parts (e.g. "Moodabidri, Dakshina Kannada, Karnataka")
            clean_name = ", ".join(parts[:3])
            _GEOCODE_CACHE[cache_key] = clean_name
            return {"place_name": clean_name, "latitude": latitude, "longitude": longitude}
        elif data.get("display_name"):
            short_name = ", ".join(data["display_name"].split(",")[:3]).strip()
            _GEOCODE_CACHE[cache_key] = short_name
            return {"place_name": short_name, "latitude": latitude, "longitude": longitude}
    except Exception:
        pass

    return {"place_name": default_name, "latitude": latitude, "longitude": longitude}


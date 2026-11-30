"""Trip routes — start, end, list, active, and trip summaries."""

from typing import Optional
from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.db.database import get_db
from app.models.vehicle import Vehicle
from app.schemas.trip import TripCreate, TripResponse, TripEnd, TripSummaryResponse
from app.services.trip_service import TripService

router = APIRouter()


@router.post("/", response_model=TripResponse, status_code=status.HTTP_201_CREATED)
async def start_trip(payload: TripCreate, db: AsyncSession = Depends(get_db)):
    """Start a new trip for a vehicle."""
    trip = await TripService.start_trip(
        vehicle_id=payload.vehicle_id,
        start_latitude=payload.start_latitude,
        start_longitude=payload.start_longitude,
        trip_name=payload.trip_name,
        source=payload.source,
        destination=payload.destination,
        intermediate_stops=payload.intermediate_stops,
        db=db,
    )
    return trip


@router.put("/{trip_id}/end", response_model=TripResponse)
async def end_trip(
    trip_id: str, payload: TripEnd, db: AsyncSession = Depends(get_db)
):
    """End an active trip."""
    trip = await TripService.end_trip(
        trip_id=trip_id,
        end_latitude=payload.end_latitude,
        end_longitude=payload.end_longitude,
        db=db,
    )
    return trip


@router.post("/end-active")
async def end_active_trips_endpoint(
    vehicle_id: Optional[str] = None, db: AsyncSession = Depends(get_db)
):
    """End all active trips for a vehicle or across the system."""
    ended = await TripService.end_all_active_trips(vehicle_id=vehicle_id, db=db)
    return {"status": "SUCCESS", "ended_count": len(ended), "trip_ids": [t.id for t in ended]}



@router.get("/active", response_model=Optional[TripResponse])
async def get_current_active_trip(owner_id: Optional[str] = None, db: AsyncSession = Depends(get_db)):
    """Get the currently active trip for the authenticated owner's vehicle."""
    if owner_id:
        veh_res = await db.execute(
            select(Vehicle).where(Vehicle.owner_id == owner_id).limit(1)
        )
    else:
        veh_res = await db.execute(select(Vehicle).limit(1))
    veh = veh_res.scalar_one_or_none()
    if not veh:
        return None
    return await TripService.get_active_trip(vehicle_id=veh.id, db=db)


@router.get("/vehicle/{vehicle_id}/active", response_model=Optional[TripResponse])
async def get_active_trip(vehicle_id: str, db: AsyncSession = Depends(get_db)):
    """Get the currently active trip for a vehicle, if any."""
    return await TripService.get_active_trip(vehicle_id=vehicle_id, db=db)


@router.get("/history", response_model=list[TripResponse])
async def list_all_trips(owner_id: Optional[str] = None, limit: int = 50, db: AsyncSession = Depends(get_db)):
    """List recent trips. When owner_id is provided, scopes to that owner's vehicle."""
    if owner_id:
        # Find vehicles for this owner
        veh_res = await db.execute(
            select(Vehicle).where(Vehicle.owner_id == owner_id)
        )
        vehicles = list(veh_res.scalars().all())
        if not vehicles:
            return []
        # Use the first/primary vehicle for this owner
        vehicle_id = vehicles[0].id
        return await TripService.list_trips(vehicle_id=vehicle_id, db=db, limit=limit)
    return await TripService.list_trips(vehicle_id=None, db=db, limit=limit)


@router.get("/vehicle/{vehicle_id}", response_model=list[TripResponse])
async def list_trips_for_vehicle(
    vehicle_id: str, limit: int = 50, db: AsyncSession = Depends(get_db)
):
    """List all trips for a vehicle."""
    return await TripService.list_trips(vehicle_id=vehicle_id, db=db, limit=limit)


@router.get("/{trip_id}", response_model=TripResponse)
async def get_trip(trip_id: str, db: AsyncSession = Depends(get_db)):
    """Get a specific trip by ID."""
    summary = await TripService.get_trip_summary(trip_id=trip_id, db=db)
    return summary


@router.get("/{trip_id}/summary", response_model=TripSummaryResponse)
async def get_trip_summary_endpoint(trip_id: str, db: AsyncSession = Depends(get_db)):
    """Get rich trip summary including waypoints count, safety events, and emergency events."""
    return await TripService.get_trip_summary(trip_id=trip_id, db=db)

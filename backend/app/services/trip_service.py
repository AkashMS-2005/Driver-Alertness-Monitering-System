"""Trip service — manages trip lifecycle, GPS distance accumulation, and trip summaries."""

import math
import logging
from datetime import datetime, timezone
from typing import Optional
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.models.trip import Trip
from app.models.location import Location
from app.models.safety_event import SafetyEvent
from app.models.emergency_event import EmergencyEvent

logger = logging.getLogger("smartdrive.trip_service")


def haversine_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate the great-circle distance between two points on the Earth (in km).

    Uses Earth radius R = 6371.0 km.
    """
    if lat1 == lat2 and lon1 == lon2:
        return 0.0

    R = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    )
    # Clip to avoid float precision issues with math.sqrt
    a = min(1.0, max(0.0, a))
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(R * c, 4)


def _safe_duration(st: Optional[datetime], et: Optional[datetime] = None) -> int:
    """Calculate duration in seconds safely converting offset-naive SQLite timestamps."""
    if not st:
        return 0
    now = datetime.now(timezone.utc)
    target_et = et or now
    st_aware = st.replace(tzinfo=timezone.utc) if st.tzinfo is None else st
    et_aware = target_et.replace(tzinfo=timezone.utc) if target_et.tzinfo is None else target_et
    return max(0, int((et_aware - st_aware).total_seconds()))


class TripService:
    """Manages trip lifecycle: start, end, location tracking, and distance accumulation."""

    @staticmethod
    def calculate_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """Expose haversine distance utility."""
        return haversine_distance_km(lat1, lon1, lat2, lon2)

    @staticmethod
    async def start_trip(
        vehicle_id: str,
        start_latitude: Optional[float] = None,
        start_longitude: Optional[float] = None,
        trip_name: Optional[str] = None,
        source: Optional[str] = None,
        destination: Optional[str] = None,
        intermediate_stops: Optional[str] = None,
        db: AsyncSession = None,
    ) -> Trip:
        """Start a new trip for a vehicle.

        Prevents creating multiple simultaneous active trips for the same vehicle.
        """
        # Validate coordinates if provided
        if start_latitude is not None and not (-90.0 <= start_latitude <= 90.0):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid start latitude {start_latitude}: must be between -90 and 90",
            )
        if start_longitude is not None and not (-180.0 <= start_longitude <= 180.0):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid start longitude {start_longitude}: must be between -180 and 180",
            )

        # Check for existing active trip for this vehicle
        active_trips_res = await db.execute(
            select(Trip).where(Trip.vehicle_id == vehicle_id, Trip.status == "ACTIVE")
        )
        existing_trip = active_trips_res.scalar_one_or_none()
        if existing_trip:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"An active trip already exists for vehicle {vehicle_id} (id={existing_trip.id}). End the current trip before starting a new one.",
            )

        now = datetime.now(timezone.utc)
        resolved_name = trip_name or (f"Trip to {destination}" if destination else "Highway Driving Session")
        trip = Trip(
            vehicle_id=vehicle_id,
            trip_name=resolved_name,
            source=source,
            destination=destination,
            intermediate_stops=intermediate_stops,
            status="ACTIVE",
            start_time=now,
            start_latitude=start_latitude,
            start_longitude=start_longitude,
            distance_km=0.0,
        )
        db.add(trip)
        await db.commit()
        await db.refresh(trip)
        logger.info(f"Started trip {trip.id} ({resolved_name}) for vehicle {vehicle_id} at {now.isoformat()}")

        # Synchronize active trip with risk engine
        try:
            from app.risk_engine.state_machine import update_active_vehicle_trip
            update_active_vehicle_trip(vehicle_id, trip.id)
        except Exception as sync_err:
            logger.warning(f"Could not update active trip in risk engine: {sync_err}")

        # Broadcast TRIP_STARTED via WebSockets
        try:
            from app.websocket.connection_manager import manager
            await manager.broadcast_to_all({
                "type": "TRIP_STARTED",
                "trip_id": trip.id,
                "vehicle_id": vehicle_id,
                "trip_name": trip.trip_name,
                "source": trip.source,
                "destination": trip.destination,
                "start_time": trip.start_time.isoformat(),
                "status": "ACTIVE",
            })
        except Exception as ws_err:
            logger.warning(f"Could not broadcast TRIP_STARTED: {ws_err}")

        trip.duration_seconds = 0
        return trip

    @staticmethod
    async def end_trip(
        trip_id: str,
        end_latitude: Optional[float],
        end_longitude: Optional[float],
        db: AsyncSession,
    ) -> Trip:
        """End an active trip and finalize distance and timestamps."""
        result = await db.execute(select(Trip).where(Trip.id == trip_id))
        trip = result.scalar_one_or_none()
        if not trip:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found")
        if trip.status != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Trip {trip_id} is already completed",
            )

        now = datetime.now(timezone.utc)

        # If end coordinates were not passed, resolve from the latest trip location
        if end_latitude is None or end_longitude is None:
            last_loc_res = await db.execute(
                select(Location)
                .where(Location.trip_id == trip.id)
                .order_by(Location.timestamp.desc())
                .limit(1)
            )
            last_loc = last_loc_res.scalar_one_or_none()
            if last_loc:
                end_latitude = last_loc.latitude
                end_longitude = last_loc.longitude

        trip.status = "COMPLETED"
        trip.end_time = now
        trip.end_latitude = end_latitude
        trip.end_longitude = end_longitude
        await db.commit()
        await db.refresh(trip)
        logger.info(
            f"Ended trip {trip.id}: distance={trip.distance_km:.2f}km, end=({end_latitude}, {end_longitude})"
        )

        # Clear active trip in risk engine
        try:
            from app.risk_engine.state_machine import update_active_vehicle_trip
            update_active_vehicle_trip(trip.vehicle_id, None)
        except Exception as sync_err:
            logger.warning(f"Could not clear active trip in risk engine: {sync_err}")

        # Broadcast TRIP_ENDED via WebSockets
        try:
            from app.websocket.connection_manager import manager
            await manager.broadcast_to_all({
                "type": "TRIP_ENDED",
                "trip_id": trip.id,
                "vehicle_id": trip.vehicle_id,
                "status": "COMPLETED",
                "end_time": trip.end_time.isoformat(),
                "distance_km": float(trip.distance_km or 0.0),
            })
        except Exception as ws_err:
            logger.warning(f"Could not broadcast TRIP_ENDED: {ws_err}")

        # Calculate duration_seconds on trip instance for API response serialization
        trip.duration_seconds = _safe_duration(trip.start_time, trip.end_time)

        return trip

    @staticmethod
    async def end_all_active_trips(vehicle_id: Optional[str], db: AsyncSession) -> list[Trip]:
        """End all currently active trips for a vehicle or across system."""
        query = select(Trip).where(Trip.status == "ACTIVE")
        if vehicle_id:
            query = query.where(Trip.vehicle_id == vehicle_id)
        result = await db.execute(query)
        active_trips = list(result.scalars().all())
        now = datetime.now(timezone.utc)
        for t in active_trips:
            t.status = "COMPLETED"
            t.end_time = now
            t.duration_seconds = _safe_duration(t.start_time, now)
        await db.commit()
        for t in active_trips:
            try:
                from app.websocket.connection_manager import manager
                await manager.broadcast_to_all({
                    "type": "TRIP_ENDED",
                    "trip_id": t.id,
                    "vehicle_id": t.vehicle_id,
                    "status": "COMPLETED",
                    "end_time": t.end_time.isoformat(),
                    "distance_km": float(t.distance_km or 0.0),
                })
            except Exception:
                pass
        return active_trips


    @staticmethod
    async def record_location(
        vehicle_id: str,
        trip_id: Optional[str],
        latitude: float,
        longitude: float,
        speed_kmh: Optional[float],
        heading: Optional[float],
        accuracy: Optional[float],
        db: AsyncSession,
        timestamp: Optional[datetime] = None,
    ) -> Location:
        """Record a GPS location sample and incrementally calculate trip distance."""
        # 1. Coordinate validation
        if not (-90.0 <= latitude <= 90.0):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid latitude {latitude}: must be between -90 and 90",
            )
        if not (-180.0 <= longitude <= 180.0):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid longitude {longitude}: must be between -180 and 180",
            )

        now = timestamp if timestamp is not None else datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        resolved_speed = speed_kmh if speed_kmh is not None and speed_kmh >= 0 else 0.0

        # 2. Check and update trip distance if attached to an active trip
        active_trip: Optional[Trip] = None
        if trip_id:
            trip_res = await db.execute(select(Trip).where(Trip.id == trip_id))
            active_trip = trip_res.scalar_one_or_none()

        # If no trip_id supplied, check if the vehicle currently has an active trip
        if not active_trip:
            active_res = await db.execute(
                select(Trip).where(Trip.vehicle_id == vehicle_id, Trip.status == "ACTIVE").limit(1)
            )
            active_trip = active_res.scalar_one_or_none()
            if active_trip:
                trip_id = active_trip.id

        if active_trip and active_trip.status == "ACTIVE":
            # Initialize trip start coordinates on first GPS position if unset
            if active_trip.start_latitude is None or active_trip.start_longitude is None:
                active_trip.start_latitude = latitude
                active_trip.start_longitude = longitude

            # Query last recorded location for this trip
            prev_res = await db.execute(
                select(Location)
                .where(Location.trip_id == active_trip.id)
                .order_by(Location.timestamp.desc())
                .limit(1)
            )
            prev_loc = prev_res.scalar_one_or_none()

            if prev_loc:
                dist_km = haversine_distance_km(
                    prev_loc.latitude, prev_loc.longitude, latitude, longitude
                )
                prev_ts = (
                    prev_loc.timestamp.replace(tzinfo=timezone.utc)
                    if prev_loc.timestamp.tzinfo is None
                    else prev_loc.timestamp
                )
                dt_sec = (now - prev_ts).total_seconds()

                # Exact duplicate point
                if prev_loc.latitude == latitude and prev_loc.longitude == longitude:
                    dist_km = 0.0
                # Filter noise / jitter: ignore movement < 4 meters (0.004 km)
                elif dist_km < 0.004:
                    dist_km = 0.0
                elif dt_sec >= 1.0:
                    # Implausible jump filter: speed > 220 km/h is GPS teleportation noise
                    calc_speed_kmh = dist_km / (dt_sec / 3600.0)
                    if calc_speed_kmh > 220.0:
                        logger.warning(
                            f"Implausible GPS jump rejected: {dist_km:.3f}km in {dt_sec:.1f}s ({calc_speed_kmh:.1f} km/h)"
                        )
                        dist_km = 0.0
                    elif resolved_speed <= 0.0:
                        resolved_speed = round(min(200.0, calc_speed_kmh), 1)
                elif dt_sec < 1.0 and dist_km > 0.05:
                    # Traveled > 50 meters in < 1 second (> 180 km/h)
                    logger.warning(
                        f"Sub-second teleportation jump rejected: {dist_km:.3f}km in {dt_sec:.2f}s"
                    )
                    dist_km = 0.0

                if dist_km > 0.0:
                    current_dist = float(active_trip.distance_km or 0.0)
                    active_trip.distance_km = round(current_dist + dist_km, 3)

        # 3. Create and store Location record
        loc = Location(
            vehicle_id=vehicle_id,
            trip_id=trip_id,
            latitude=latitude,
            longitude=longitude,
            speed_kmh=resolved_speed,
            heading=heading,
            timestamp=now,
        )
        db.add(loc)
        await db.commit()
        await db.refresh(loc)
        return loc

    @staticmethod
    async def get_active_trip(vehicle_id: str, db: AsyncSession) -> Optional[Trip]:
        """Fetch the currently active trip for a vehicle, with live duration."""
        result = await db.execute(
            select(Trip).where(Trip.vehicle_id == vehicle_id, Trip.status == "ACTIVE").limit(1)
        )
        trip = result.scalar_one_or_none()
        if trip:
            st_tz = (
                trip.start_time.replace(tzinfo=timezone.utc)
                if trip.start_time.tzinfo is None
                else trip.start_time
            )
            trip.duration_seconds = max(0, int((datetime.now(timezone.utc) - st_tz).total_seconds()))
            # Count safety events
            ev_res = await db.execute(
                select(SafetyEvent.event_type, SafetyEvent.driver_status).where(SafetyEvent.trip_id == trip.id)
            )
            events = ev_res.all()
            trip.safety_events_count = len(events)
            trip.drowsy_count = sum(1 for et, ds in events if "DROWSY" in (et or "").upper() or "DROWSY" in (ds or "").upper())
            trip.microsleep_count = sum(1 for et, ds in events if "MICROSLEEP" in (et or "").upper() or "MICROSLEEP" in (ds or "").upper() or "SLEEP" in (ds or "").upper())
            trip.awake_count = sum(1 for et, ds in events if "AWAKE" in (et or "").upper() or "ALERT" in (ds or "").upper() or "NORMAL" in (ds or "").upper())
        return trip

    @staticmethod
    async def list_trips(
        vehicle_id: Optional[str], db: AsyncSession, limit: int = 50
    ) -> list[Trip]:
        """List trips ordered by start_time descending with event statistics."""
        query = select(Trip)
        if vehicle_id:
            query = query.where(Trip.vehicle_id == vehicle_id)
        query = query.order_by(Trip.start_time.desc()).limit(limit)
        result = await db.execute(query)
        trips = list(result.scalars().all())

        now = datetime.now(timezone.utc)
        for t in trips:
            st_tz = (
                t.start_time.replace(tzinfo=timezone.utc)
                if t.start_time.tzinfo is None
                else t.start_time
            )
            if t.status == "ACTIVE":
                t.duration_seconds = max(0, int((now - st_tz).total_seconds()))
            elif t.end_time:
                end_tz = (
                    t.end_time.replace(tzinfo=timezone.utc)
                    if t.end_time.tzinfo is None
                    else t.end_time
                )
                t.duration_seconds = max(0, int((end_tz - st_tz).total_seconds()))
            else:
                t.duration_seconds = 0

            # Count safety events for this trip
            ev_res = await db.execute(
                select(SafetyEvent.event_type, SafetyEvent.driver_status).where(SafetyEvent.trip_id == t.id)
            )
            events = ev_res.all()
            t.safety_events_count = len(events)
            t.drowsy_count = sum(1 for et, ds in events if "DROWSY" in (et or "").upper() or "DROWSY" in (ds or "").upper())
            t.microsleep_count = sum(1 for et, ds in events if "MICROSLEEP" in (et or "").upper() or "MICROSLEEP" in (ds or "").upper() or "SLEEP" in (ds or "").upper())
            t.awake_count = sum(1 for et, ds in events if "AWAKE" in (et or "").upper() or "ALERT" in (ds or "").upper() or "NORMAL" in (ds or "").upper())

        return trips

    @staticmethod
    async def get_trip_summary(trip_id: str, db: AsyncSession) -> dict:
        """Build a comprehensive summary for a given trip."""
        trip_res = await db.execute(select(Trip).where(Trip.id == trip_id))
        trip = trip_res.scalar_one_or_none()
        if not trip:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found")

        # Duration
        now = datetime.now(timezone.utc)
        st_tz = (
            trip.start_time.replace(tzinfo=timezone.utc)
            if trip.start_time.tzinfo is None
            else trip.start_time
        )
        if trip.status == "ACTIVE":
            duration_seconds = max(0, int((now - st_tz).total_seconds()))
        elif trip.end_time:
            end_tz = (
                trip.end_time.replace(tzinfo=timezone.utc)
                if trip.end_time.tzinfo is None
                else trip.end_time
            )
            duration_seconds = max(0, int((end_tz - st_tz).total_seconds()))
        else:
            duration_seconds = 0

        # Counts
        loc_count_res = await db.execute(
            select(func.count(Location.id)).where(Location.trip_id == trip.id)
        )
        waypoints_count = loc_count_res.scalar() or 0

        safety_events_res = await db.execute(
            select(SafetyEvent)
            .where(SafetyEvent.trip_id == trip.id)
            .order_by(SafetyEvent.timestamp.desc())
        )
        safety_events = list(safety_events_res.scalars().all())

        emergency_events_res = await db.execute(
            select(EmergencyEvent)
            .where(EmergencyEvent.trip_id == trip.id)
            .order_by(EmergencyEvent.detected_at.desc())
        )
        emergency_events = list(emergency_events_res.scalars().all())

        drowsy_count = sum(1 for ev in safety_events if "DROWSY" in (ev.event_type or "").upper() or "DROWSY" in (ev.driver_status or "").upper())
        microsleep_count = sum(1 for ev in safety_events if "MICROSLEEP" in (ev.event_type or "").upper() or "MICROSLEEP" in (ev.driver_status or "").upper() or "SLEEP" in (ev.driver_status or "").upper())
        awake_count = sum(1 for ev in safety_events if "AWAKE" in (ev.event_type or "").upper() or "ALERT" in (ev.driver_status or "").upper() or "NORMAL" in (ev.driver_status or "").upper())

        return {
            "id": trip.id,
            "vehicle_id": trip.vehicle_id,
            "trip_name": trip.trip_name,
            "source": trip.source,
            "destination": trip.destination,
            "intermediate_stops": trip.intermediate_stops,
            "status": trip.status,
            "start_time": trip.start_time.isoformat(),
            "end_time": trip.end_time.isoformat() if trip.end_time else None,
            "duration_seconds": duration_seconds,
            "distance_km": float(trip.distance_km or 0.0),
            "start_latitude": trip.start_latitude,
            "start_longitude": trip.start_longitude,
            "end_latitude": trip.end_latitude,
            "end_longitude": trip.end_longitude,
            "waypoints_count": waypoints_count,
            "safety_events_count": len(safety_events),
            "drowsy_count": drowsy_count,
            "microsleep_count": microsleep_count,
            "awake_count": awake_count,
            "emergency_events_count": len(emergency_events),
            "safety_events": [
                {
                    "id": ev.id,
                    "timestamp": ev.timestamp.isoformat(),
                    "state": ev.driver_status.upper(),
                    "risk_level": ev.risk_level,
                    "description": ev.description,
                }
                for ev in safety_events
            ],
            "emergency_events": [
                {
                    "id": em.id,
                    "status": em.status,
                    "microsleep_count": em.microsleep_count,
                    "drowsiness_percentage": em.drowsiness_percentage,
                    "triggered_at": em.triggered_at.isoformat() if em.triggered_at else None,
                    "place_name": em.place_name,
                }
                for em in emergency_events
            ],
        }

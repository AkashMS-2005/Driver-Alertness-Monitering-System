from typing import Optional
from datetime import datetime, timezone
import uuid
from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_
from app.db.database import get_db
from app.models.safety_event import SafetyEvent
from app.models.vehicle import Vehicle
from app.schemas.safety_event import SafetyEventResponse, SafetyEventCreate
from app.risk_engine.state_machine import risk_engine
from app.ai_client.ai_ws_client import ai_ws_client
from app.websocket.connection_manager import manager

router = APIRouter()


@router.post("/events", response_model=SafetyEventResponse, status_code=status.HTTP_201_CREATED)
async def create_safety_event(
    payload: SafetyEventCreate,
    db: AsyncSession = Depends(get_db),
):
    """Manually or externally record a safety event."""
    event = SafetyEvent(
        id=str(uuid.uuid4()),
        trip_id=payload.trip_id,
        vehicle_id=payload.vehicle_id,
        event_type=payload.event_type,
        risk_level=payload.risk_level,
        driver_status=payload.driver_status,
        distraction_status=payload.distraction_status or "Normal",
        prev_state=payload.prev_state,
        new_state=payload.new_state,
        description=payload.description,
        fatigue_level=payload.fatigue_level,
        ear=payload.ear,
        mar=payload.mar,
        perclos=payload.perclos,
        speed_kmh=payload.speed_kmh,
        latitude=payload.latitude,
        longitude=payload.longitude,
        timestamp=payload.timestamp or datetime.now(timezone.utc),
    )
    db.add(event)
    await db.flush()
    await db.refresh(event)

    # Broadcast via WebSocket
    try:
        await manager.broadcast_to_all({
            "type": "SAFETY_EVENT",
            "id": event.id,
            "trip_id": event.trip_id,
            "vehicle_id": event.vehicle_id,
            "event_type": event.event_type,
            "risk_level": event.risk_level,
            "driver_status": event.driver_status,
            "description": event.description,
            "timestamp": event.timestamp.isoformat(),
        })
    except Exception:
        pass

    return event


@router.get("/events", response_model=list[SafetyEventResponse])
async def list_all_safety_events(
    event_type: Optional[str] = None,
    trip_id: Optional[str] = None,
    vehicle_id: Optional[str] = None,
    owner_id: Optional[str] = None,
    limit: int = 100,
    db: AsyncSession = Depends(get_db),
):
    """List recent safety events scoped to vehicle or owner when provided."""
    query = select(SafetyEvent)

    if vehicle_id:
        query = query.where(SafetyEvent.vehicle_id == vehicle_id)
    elif owner_id:
        v_res = await db.execute(select(Vehicle.id).where(Vehicle.owner_id == owner_id))
        v_ids = list(v_res.scalars().all())
        if not v_ids:
            return []
        query = query.where(SafetyEvent.vehicle_id.in_(v_ids))

    if trip_id:
        query = query.where(SafetyEvent.trip_id == trip_id)

    if event_type:
        et = event_type.upper()
        if et in ("MICROSLEEP", "SLEEP"):
            query = query.where(
                or_(
                    SafetyEvent.event_type.ilike("%MICROSLEEP%"),
                    SafetyEvent.driver_status.ilike("%Microsleep%"),
                    SafetyEvent.driver_status.ilike("%Sleeping%"),
                )
            )
        elif et == "DROWSY":
            query = query.where(
                or_(
                    SafetyEvent.event_type.ilike("%DROWSY%"),
                    SafetyEvent.driver_status.ilike("%Drowsy%"),
                )
            )
        elif et in ("AWAKE", "NORMAL", "ALERT"):
            query = query.where(
                or_(
                    SafetyEvent.event_type.ilike("%AWAKE%"),
                    SafetyEvent.driver_status.ilike("%Normal%"),
                    SafetyEvent.driver_status.ilike("%Alert%"),
                )
            )
        else:
            query = query.where(SafetyEvent.event_type.ilike(f"%{event_type}%"))

    result = await db.execute(
        query.order_by(SafetyEvent.timestamp.desc()).limit(limit)
    )
    events = result.scalars().all()
    return events


@router.get("/stats")
async def get_safety_stats(
    trip_id: Optional[str] = None,
    vehicle_id: Optional[str] = None,
    owner_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    """Get aggregate statistics for the owner dashboard."""
    drowsy_cond = or_(
        SafetyEvent.event_type.ilike("%DROWSY%"),
        SafetyEvent.driver_status.ilike("%Drowsy%"),
    )
    microsleep_cond = or_(
        SafetyEvent.event_type.ilike("%MICROSLEEP%"),
        SafetyEvent.driver_status.ilike("%Microsleep%"),
        SafetyEvent.driver_status.ilike("%Sleeping%"),
    )
    awake_cond = or_(
        SafetyEvent.event_type.ilike("%AWAKE%"),
        SafetyEvent.driver_status.ilike("%Normal%"),
        SafetyEvent.driver_status.ilike("%Alert%"),
    )

    drowsy_q = select(func.count(SafetyEvent.id)).where(drowsy_cond)
    micro_q = select(func.count(SafetyEvent.id)).where(microsleep_cond)
    awake_q = select(func.count(SafetyEvent.id)).where(awake_cond)
    total_q = select(func.count(SafetyEvent.id))

    v_ids = []
    if vehicle_id:
        v_ids = [vehicle_id]
    elif owner_id:
        v_res = await db.execute(select(Vehicle.id).where(Vehicle.owner_id == owner_id))
        v_ids = list(v_res.scalars().all())
        if not v_ids:
            return {
                "current_state": "NORMAL",
                "current_risk": "LOW",
                "total_events_count": 0,
                "drowsy_events_count": 0,
                "microsleep_events_count": 0,
                "awake_recoveries_count": 0,
                "latest_perclos": 0.0,
            }

    if v_ids:
        drowsy_q = drowsy_q.where(SafetyEvent.vehicle_id.in_(v_ids))
        micro_q = micro_q.where(SafetyEvent.vehicle_id.in_(v_ids))
        awake_q = awake_q.where(SafetyEvent.vehicle_id.in_(v_ids))
        total_q = total_q.where(SafetyEvent.vehicle_id.in_(v_ids))

    if trip_id:
        drowsy_q = drowsy_q.where(SafetyEvent.trip_id == trip_id)
        micro_q = micro_q.where(SafetyEvent.trip_id == trip_id)
        awake_q = awake_q.where(SafetyEvent.trip_id == trip_id)
        total_q = total_q.where(SafetyEvent.trip_id == trip_id)

    drowsy_res = await db.execute(drowsy_q)
    microsleep_res = await db.execute(micro_q)
    awake_res = await db.execute(awake_q)
    total_res = await db.execute(total_q)

    drowsy_count = drowsy_res.scalar() or 0
    microsleep_count = microsleep_res.scalar() or 0
    awake_count = awake_res.scalar() or 0
    total_events = total_res.scalar() or 0

    # In-memory recent events supplement
    in_mem_events = risk_engine.get_recent_events(limit=20)
    for evt in in_mem_events:
        st = (evt.get("state") or "").upper()
        if "DROWSY" in st and drowsy_count == 0:
            drowsy_count += 1
        elif "MICROSLEEP" in st and microsleep_count == 0:
            microsleep_count += 1
        elif ("AWAKE" in st or "NORMAL" in st) and awake_count == 0:
            awake_count += 1

    latest_perclos = 0.0
    if ai_ws_client.latest_drowsiness:
        latest_perclos = float(ai_ws_client.latest_drowsiness.get("perclos", 0.0))

    return {
        "current_state": risk_engine.current_state,
        "current_risk": "HIGH" if risk_engine.current_state == "MICROSLEEP" else "MEDIUM" if risk_engine.current_state == "DROWSY" else "LOW",
        "total_events_count": max(total_events, len(in_mem_events)),
        "drowsy_events_count": drowsy_count,
        "microsleep_events_count": microsleep_count,
        "awake_recoveries_count": awake_count,
        "latest_perclos": latest_perclos,
    }


@router.get("/trip/{trip_id}", response_model=list[SafetyEventResponse])
async def list_safety_events_for_trip(
    trip_id: str, db: AsyncSession = Depends(get_db)
):
    """List all safety events for a specific trip."""
    result = await db.execute(
        select(SafetyEvent)
        .where(SafetyEvent.trip_id == trip_id)
        .order_by(SafetyEvent.timestamp.desc())
    )
    return result.scalars().all()


@router.get("/vehicle/{vehicle_id}", response_model=list[SafetyEventResponse])
async def list_safety_events_for_vehicle(
    vehicle_id: str,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
):
    """List recent safety events for a vehicle."""
    result = await db.execute(
        select(SafetyEvent)
        .where(SafetyEvent.vehicle_id == vehicle_id)
        .order_by(SafetyEvent.timestamp.desc())
        .limit(limit)
    )
    return result.scalars().all()

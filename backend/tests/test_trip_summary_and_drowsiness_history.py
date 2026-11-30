"""Automated End-to-End Verification Tests for:
1. Feature 1: Trip Summary (Source, Destination, Active State, Completed History, Event Breakdowns)
2. Feature 2: Drowsiness History (State Transitions, Metric Persistence, Stats Calculation, Event Filtering)
3. Multi-Tenant Authorization & Integrity

Run with:
    cd backend
    python tests/test_trip_summary_and_drowsiness_history.py
"""

import sys
import asyncio
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path

# Add backend to sys.path
BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from fastapi import HTTPException
from sqlalchemy import select, delete
from app.db.database import async_session, init_db
from app.models.owner import Owner
from app.models.vehicle import Vehicle
from app.models.trip import Trip
from app.models.safety_event import SafetyEvent
from app.services.trip_service import TripService
from app.risk_engine.state_machine import (
    SafetyStateMachine,
    STATE_NORMAL,
    STATE_DROWSY,
    STATE_MICROSLEEP,
    update_active_vehicle_trip,
    get_active_trip_id_for_vehicle,
)
from app.schemas.safety_event import SafetyEventCreate


async def run_all_tests():
    print("=" * 75)
    print("SMARTDRIVE GUARDIAN -- TRIP SUMMARY & DROWSINESS HISTORY TEST SUITE")
    print("=" * 75)

    await init_db()

    # -------------------------------------------------------------------------
    # SETUP: Create two distinct owners and vehicles for tenant isolation tests
    # -------------------------------------------------------------------------
    async with async_session() as db:
        # Owner A
        owner_a_email = f"owner_a_{uuid.uuid4().hex[:6]}@smartdrive.local"
        owner_a = Owner(name="Owner Alpha", email=owner_a_email, password_hash="dummy")
        db.add(owner_a)
        await db.flush()
        veh_a = Vehicle(owner_id=owner_a.id, plate_number=f"KA-01-{uuid.uuid4().hex[:4].upper()}", make="Tata", model="Nexon EV", year=2024)
        db.add(veh_a)

        # Owner B
        owner_b_email = f"owner_b_{uuid.uuid4().hex[:6]}@smartdrive.local"
        owner_b = Owner(name="Owner Beta", email=owner_b_email, password_hash="dummy")
        db.add(owner_b)
        await db.flush()
        veh_b = Vehicle(owner_id=owner_b.id, plate_number=f"MH-02-{uuid.uuid4().hex[:4].upper()}", make="Mahindra", model="XUV700", year=2024)
        db.add(veh_b)

        await db.commit()
        await db.refresh(owner_a)
        await db.refresh(veh_a)
        await db.refresh(owner_b)
        await db.refresh(veh_b)

        owner_a_id = owner_a.id
        veh_a_id = veh_a.id
        owner_b_id = owner_b.id
        veh_b_id = veh_b.id

    print(f"[SETUP] Created Owner A ({owner_a_id}, Vehicle {veh_a_id})")
    print(f"[SETUP] Created Owner B ({owner_b_id}, Vehicle {veh_b_id})")

    # -------------------------------------------------------------------------
    # TEST 1: Owner A configures and starts a trip with source and destination
    # -------------------------------------------------------------------------
    print("\n--- TEST 1: Start Trip with Source, Destination, Stops & Persistence ---")
    async with async_session() as db:
        trip = await TripService.start_trip(
            vehicle_id=veh_a_id,
            start_latitude=12.9716,
            start_longitude=77.5946,
            trip_name="Bengaluru to Chennai Expressway Run",
            source="Bengaluru Electronic City Toll Plaza",
            destination="Chennai Outer Ring Road Interchange",
            intermediate_stops="Attibele Toll, Krishnagiri Toll",
            db=db,
        )
        assert trip.id is not None
        assert trip.status == "ACTIVE"
        assert trip.source == "Bengaluru Electronic City Toll Plaza"
        assert trip.destination == "Chennai Outer Ring Road Interchange"
        assert trip.intermediate_stops == "Attibele Toll, Krishnagiri Toll"
        assert trip.start_time is not None
        assert trip.end_time is None
        trip_a_id = trip.id

    # Verify synchronization with active trip lookup
    active_in_engine = get_active_trip_id_for_vehicle(veh_a_id)
    assert active_in_engine == trip_a_id, f"Expected {trip_a_id}, got {active_in_engine}"
    print(f"PASS: Trip {trip_a_id} created with custom source, destination, and synced with risk engine.")

    # -------------------------------------------------------------------------
    # TEST 2: Active trip persists across session queries (simulating page reload)
    # -------------------------------------------------------------------------
    print("\n--- TEST 2: Active Trip Retrieval Across DB Sessions ---")
    async with async_session() as db:
        active = await TripService.get_active_trip(veh_a_id, db)
        assert active is not None
        assert active.id == trip_a_id
        assert active.status == "ACTIVE"
        assert active.source == "Bengaluru Electronic City Toll Plaza"
        assert active.destination == "Chennai Outer Ring Road Interchange"
    print("PASS: Active trip retrieved successfully across distinct database sessions.")

    # -------------------------------------------------------------------------
    # TEST 3: Prevent duplicate active trips for the same vehicle
    # -------------------------------------------------------------------------
    print("\n--- TEST 3: Reject Duplicate Trip Start Requests ---")
    async with async_session() as db:
        try:
            await TripService.start_trip(
                vehicle_id=veh_a_id,
                start_latitude=12.9716,
                start_longitude=77.5946,
                source="New Source",
                destination="New Destination",
                db=db,
            )
            assert False, "Expected HTTPException 400 when vehicle already has active trip"
        except HTTPException as exc:
            assert exc.status_code == 400
            assert "active trip already exists" in exc.detail.lower()
    print("PASS: Duplicate trip start rejected with 400 error.")

    # -------------------------------------------------------------------------
    # TEST 4: Drowsiness State Machine generates & persists events with active trip
    # -------------------------------------------------------------------------
    update_active_vehicle_trip(veh_a_id, trip_a_id)
    sm = SafetyStateMachine()

    # Transition 1: NORMAL -> DROWSY
    print("  -> Triggering NORMAL -> DROWSY transition")
    res1 = await sm.process_ai_event({
        "state": STATE_DROWSY,
        "ear": 0.21,
        "mar": 0.65,
        "perclos": 42.5,
        "head_state": "DEVIATING",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })
    assert res1["state"] == STATE_DROWSY
    assert res1["state_changed"] is True
    await asyncio.sleep(0.3)  # Allow async background task to persist

    # Repeated DROWSY frame (same state) - should NOT create duplicate transition event
    print("  -> Triggering repeated DROWSY frame (no transition)")
    res1_dup = await sm.process_ai_event({
        "state": STATE_DROWSY,
        "ear": 0.20,
        "mar": 0.64,
        "perclos": 44.0,
        "head_state": "DEVIATING",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })
    assert res1_dup["state_changed"] is False
    await asyncio.sleep(0.2)

    # Transition 2: DROWSY -> MICROSLEEP
    print("  -> Triggering DROWSY -> MICROSLEEP transition")
    res2 = await sm.process_ai_event({
        "state": STATE_MICROSLEEP,
        "ear": 0.12,
        "mar": 0.15,
        "perclos": 88.0,
        "head_state": "DISTRACTED",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })
    assert res2["state"] == STATE_MICROSLEEP
    assert res2["state_changed"] is True
    await asyncio.sleep(0.3)

    # Repeated MICROSLEEP frame
    res2_dup = await sm.process_ai_event({
        "state": STATE_MICROSLEEP,
        "ear": 0.11,
        "mar": 0.14,
        "perclos": 91.0,
        "head_state": "DISTRACTED",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })
    assert res2_dup["state_changed"] is False
    await asyncio.sleep(0.2)

    # Transition 3: MICROSLEEP -> NORMAL (AWAKE RECOVERY)
    print("  -> Triggering MICROSLEEP -> NORMAL (Awake Recovery)")
    res3 = await sm.process_ai_event({
        "state": STATE_NORMAL,
        "ear": 0.32,
        "mar": 0.22,
        "perclos": 5.0,
        "head_state": "NORMAL",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })
    assert res3["state"] == STATE_NORMAL
    assert res3["state_changed"] is True
    await asyncio.sleep(0.4)

    # Verify persisted records in database
    async with async_session() as db:
        ev_query = await db.execute(
            select(SafetyEvent).where(SafetyEvent.trip_id == trip_a_id).order_by(SafetyEvent.timestamp.asc())
        )
        events = ev_query.scalars().all()
        assert len(events) == 3, f"Expected exactly 3 safety events (DROWSY, MICROSLEEP, AWAKE), found {len(events)}"

        types = [e.event_type for e in events]
        assert types == ["DROWSY_WARNING", "MICROSLEEP_ALERT", "AWAKE_RECOVERY"], f"Got types: {types}"

        # Verify telemetry attributes
        drowsy_ev = events[0]
        assert drowsy_ev.prev_state == "NORMAL"
        assert drowsy_ev.new_state == "DROWSY"
        assert drowsy_ev.ear is not None and abs(drowsy_ev.ear - 0.21) < 0.01
        assert drowsy_ev.mar is not None and abs(drowsy_ev.mar - 0.65) < 0.01
        assert drowsy_ev.perclos is not None and abs(drowsy_ev.perclos - 42.5) < 0.1

        sleep_ev = events[1]
        assert sleep_ev.prev_state == "DROWSY"
        assert sleep_ev.new_state == "MICROSLEEP"
        assert sleep_ev.risk_level in ("HIGH", "CRITICAL")

        awake_ev = events[2]
        assert awake_ev.prev_state == "MICROSLEEP"
        assert awake_ev.new_state == "NORMAL"
        assert awake_ev.risk_level == "LOW"

    print("PASS: Exactly 3 safety events persisted with full telemetry and linked to active trip ID.")

    print("\n--- TEST 5: Record Route GPS Waypoints & Verify Distance ---")
    base_t = datetime.now(timezone.utc)
    waypoints = [
        (12.9716, 77.5946, 0.0),
        (12.9750, 77.5960, 42.0),
        (12.9800, 77.5980, 50.0),
    ]
    async with async_session() as db:
        for i, (lat, lon, spd) in enumerate(waypoints):
            await TripService.record_location(
                vehicle_id=veh_a_id,
                trip_id=trip_a_id,
                latitude=lat,
                longitude=lon,
                speed_kmh=spd,
                heading=45.0,
                accuracy=5.0,
                timestamp=base_t + timedelta(seconds=i * 30),
                db=db,
            )

        # Check accumulated distance
        active_trip_chk = await TripService.get_active_trip(veh_a_id, db)
        assert active_trip_chk.distance_km > 0.5, f"Expected > 0.5 km, got {active_trip_chk.distance_km}"
    print(f"PASS: Waypoints recorded and distance computed ({active_trip_chk.distance_km:.2f} km).")

    # -------------------------------------------------------------------------
    # TEST 6: End Trip persists end time, duration, and status COMPLETED
    # -------------------------------------------------------------------------
    print("\n--- TEST 6: End Trip Lifecycle & Duration Persisted ---")
    async with async_session() as db:
        completed = await TripService.end_trip(
            trip_id=trip_a_id,
            end_latitude=12.5283,
            end_longitude=78.2144,
            db=db,
        )
        assert completed.status == "COMPLETED"
        assert completed.end_time is not None
        assert completed.duration_seconds is not None
        assert completed.duration_seconds >= 0

    # Ensure risk engine active trip was cleared
    assert get_active_trip_id_for_vehicle(veh_a_id) is None
    print(f"PASS: Trip {trip_a_id} ended with status COMPLETED, duration {completed.duration_seconds}s.")

    # -------------------------------------------------------------------------
    # TEST 7: Prevent ending an already completed trip
    # -------------------------------------------------------------------------
    print("\n--- TEST 7: Reject Repeated End Trip Requests ---")
    async with async_session() as db:
        try:
            await TripService.end_trip(trip_id=trip_a_id, end_latitude=None, end_longitude=None, db=db)
            assert False, "Expected HTTPException 400 when ending already completed trip"
        except HTTPException as exc:
            assert exc.status_code == 400
            assert "is already completed" in exc.detail
    print("PASS: Repeated end trip request rejected with 400 error.")

    # -------------------------------------------------------------------------
    # TEST 8: Completed Trip Summary and History Breakdown
    # -------------------------------------------------------------------------
    print("\n--- TEST 8: Trip Summary API returns Event Counts & Details ---")
    async with async_session() as db:
        summary = await TripService.get_trip_summary(trip_a_id, db)
        assert summary["id"] == trip_a_id
        assert summary["status"] == "COMPLETED"
        assert summary["source"] == "Bengaluru Electronic City Toll Plaza"
        assert summary["destination"] == "Chennai Outer Ring Road Interchange"
        assert summary["safety_events_count"] == 3
        assert summary["drowsy_count"] == 1
        assert summary["microsleep_count"] == 1
        assert summary["awake_count"] == 1
        assert len(summary["safety_events"]) == 3
        assert summary["waypoints_count"] == 3

    print("PASS: Trip summary accurately reflects all 3 safety events and route points.")

    # -------------------------------------------------------------------------
    # TEST 9: List Trips History returns populated list with event statistics
    # -------------------------------------------------------------------------
    print("\n--- TEST 9: List Trips History Table Data ---")
    async with async_session() as db:
        history = await TripService.list_trips(veh_a_id, limit=10, db=db)
        assert len(history) >= 1
        trip_entry = next((t for t in history if t.id == trip_a_id), None)
        assert trip_entry is not None
        assert trip_entry.source == "Bengaluru Electronic City Toll Plaza"
        assert trip_entry.destination == "Chennai Outer Ring Road Interchange"
        assert trip_entry.safety_events_count == 3
        assert trip_entry.drowsy_count == 1
        assert trip_entry.microsleep_count == 1
        assert trip_entry.awake_count == 1
    print("PASS: Trip history list includes completed trip with complete event breakdown.")

    # -------------------------------------------------------------------------
    # TEST 10: Multi-Tenant Isolation: Owner B cannot access Owner A's trip
    # -------------------------------------------------------------------------
    print("\n--- TEST 10: Multi-Tenant Authorization Check ---")
    async with async_session() as db:
        # Owner B's vehicle query should NOT include trip_a
        history_b = await TripService.list_trips(veh_b_id, limit=10, db=db)
        assert not any(t.id == trip_a_id for t in history_b)

        # Checking active trip for vehicle B should return None
        active_b = await TripService.get_active_trip(veh_b_id, db)
        assert active_b is None
    print("PASS: Owner B cannot see or access Owner A's trip records.")

    # -------------------------------------------------------------------------
    # TEST 11: Safety Events when NO trip is active (nullable trip_id)
    # -------------------------------------------------------------------------
    update_active_vehicle_trip(veh_b_id, None)
    sm_standalone = SafetyStateMachine()
    await sm_standalone.process_ai_event({
        "state": STATE_DROWSY,
        "ear": 0.19,
        "mar": 0.70,
        "perclos": 50.0,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })
    await asyncio.sleep(0.4)

    async with async_session() as db:
        res_standalone = await db.execute(
            select(SafetyEvent).where(SafetyEvent.vehicle_id == veh_b_id, SafetyEvent.trip_id.is_(None))
        )
        standalone_events = res_standalone.scalars().all()
        assert len(standalone_events) >= 1, "Expected safety event with trip_id=None to persist without error"
        assert standalone_events[0].trip_id is None
        assert standalone_events[0].event_type == "DROWSY_WARNING"
    print("PASS: Safety event persisted with trip_id=None without database constraint violations.")

    print("\n" + "=" * 75)
    print("ALL 11 END-TO-END VERIFICATION TESTS PASSED SUCCESSFULLY!")
    print("=" * 75)


if __name__ == "__main__":
    asyncio.run(run_all_tests())

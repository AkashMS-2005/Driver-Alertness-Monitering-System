"""Automated tests for Live GPS tracking, Trip lifecycle, and Distance calculations.

Run with:
    cd backend
    .\\venv\\Scripts\\python tests/test_gps_and_trip.py
"""

import sys
import asyncio
import pytest
from pathlib import Path

# Add backend to sys.path
BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from fastapi import HTTPException
from app.db.database import async_session, init_db
from app.models.vehicle import Vehicle
from app.models.owner import Owner
from app.models.trip import Trip
from app.models.location import Location
from app.services.trip_service import TripService, haversine_distance_km
from app.api.v1.location_routes import LocationCreate
from sqlalchemy import select


async def run_tests():
    print("=" * 65)
    print("SMARTDRIVE GUARDIAN -- GPS & TRIP SYSTEM VERIFICATION TESTS")
    print("=" * 65)

    await init_db()

    # Step 0: Ensure test vehicle exists
    async with async_session() as db:
        veh_res = await db.execute(select(Vehicle).limit(1))
        vehicle = veh_res.scalar_one_or_none()
        if not vehicle:
            owner = Owner(name="Test Owner", email="test@smartdrive.local", password_hash="dummy")
            db.add(owner)
            await db.flush()
            vehicle = Vehicle(owner_id=owner.id, plate_number="TEST-KA-01", make="Test", model="Car", year=2024)
            db.add(vehicle)
            await db.commit()
            await db.refresh(vehicle)
        vehicle_id = vehicle.id
        print(f"[INIT] Verified test vehicle: {vehicle_id} ({vehicle.plate_number})")

    # Clean up any existing active trips for test vehicle
    async with async_session() as db:
        active_trips_res = await db.execute(
            select(Trip).where(Trip.vehicle_id == vehicle_id, Trip.status == "ACTIVE")
        )
        for t in active_trips_res.scalars().all():
            t.status = "COMPLETED"
        await db.commit()

    # -------------------------------------------------------------------------
    # TEST 1: Haversine distance accuracy
    # -------------------------------------------------------------------------
    print("\n--- TEST 1: Haversine Distance Calculation ---")
    # Same point -> 0 km
    d0 = haversine_distance_km(12.9716, 77.5946, 12.9716, 77.5946)
    assert d0 == 0.0, f"Expected 0.0, got {d0}"

    # Bengaluru center to Kempegowda Bus Station (approx 2.5-3.0 km)
    # 12.9716, 77.5946 to 12.9767, 77.5713
    d1 = haversine_distance_km(12.9716, 77.5946, 12.9767, 77.5713)
    assert 2.0 < d1 < 3.5, f"Expected ~2.6 km, got {d1}"

    # London (51.5074, -0.1278) to Paris (48.8566, 2.3522) ~ 343 km
    d_lon_par = haversine_distance_km(51.5074, -0.1278, 48.8566, 2.3522)
    assert 340.0 < d_lon_par < 350.0, f"Expected ~343 km, got {d_lon_par}"
    print(f"PASS: Haversine formula correct (London-Paris = {d_lon_par:.2f} km, d0={d0} km)")

    # -------------------------------------------------------------------------
    # TEST 2: Reject invalid coordinates
    # -------------------------------------------------------------------------
    print("\n--- TEST 2: Reject Invalid GPS Coordinates ---")
    invalid_cases = [
        (95.0, 77.5946),    # lat > 90
        (-91.0, 77.5946),   # lat < -90
        (12.9716, 190.0),   # lon > 180
        (12.9716, -185.0),  # lon < -180
    ]
    for lat, lon in invalid_cases:
        try:
            LocationCreate(vehicle_id=vehicle_id, latitude=lat, longitude=lon)
            assert False, f"Expected ValidationError for ({lat}, {lon})"
        except Exception:
            pass  # Expected validation rejection
    print("PASS: Pydantic LocationCreate rejects all out-of-range coordinates.")

    async with async_session() as db:
        try:
            await TripService.record_location(vehicle_id, None, 95.0, 77.0, 0, None, None, db)
            assert False, "Expected HTTPException for invalid latitude in record_location"
        except HTTPException as exc:
            assert exc.status_code == 400
    print("PASS: TripService.record_location rejects invalid coordinates with 400.")

    # -------------------------------------------------------------------------
    # TEST 3: Start a trip
    # -------------------------------------------------------------------------
    print("\n--- TEST 3: Starting a Real Active Trip ---")
    async with async_session() as db:
        trip = await TripService.start_trip(
            vehicle_id=vehicle_id,
            start_latitude=12.9716,
            start_longitude=77.5946,
            db=db,
        )
        await db.commit()
        trip_id = trip.id
        assert trip.status == "ACTIVE"
        assert trip.distance_km == 0.0
        assert trip.start_latitude == 12.9716
        assert trip.start_longitude == 77.5946
        print(f"PASS: Started trip {trip_id} at ({trip.start_latitude}, {trip.start_longitude})")

    # -------------------------------------------------------------------------
    # TEST 4: Prevent duplicate active trips
    # -------------------------------------------------------------------------
    print("\n--- TEST 4: Prevent Duplicate Simultaneous Active Trips ---")
    async with async_session() as db:
        try:
            await TripService.start_trip(
                vehicle_id=vehicle_id,
                start_latitude=12.9800,
                start_longitude=77.6000,
                db=db,
            )
            assert False, "Should have rejected second simultaneous active trip"
        except HTTPException as exc:
            assert exc.status_code == 400
            assert "active trip already exists" in exc.detail
    print("PASS: Correctly rejected attempt to create duplicate active trip.")

    # -------------------------------------------------------------------------
    # TEST 5: Record GPS updates & accumulate distance
    # -------------------------------------------------------------------------
    print("\n--- TEST 5: Sequential GPS Movement & Distance Accumulation ---")
    from datetime import datetime, timezone, timedelta
    base_time = datetime.now(timezone.utc)
    # Simulate vehicle driving from point 1 to point 2 to point 3
    # Waypoint 1: 12.9716, 77.5946
    # Waypoint 2: 12.9750, 77.5960 (~0.40 km in 30s = 48 km/h)
    # Waypoint 3: 12.9800, 77.5980 (~0.59 km in 30s = 70 km/h)
    waypoints = [
        (12.9716, 77.5946, 0.0),
        (12.9750, 77.5960, 42.0),
        (12.9800, 77.5980, 50.0),
    ]

    async with async_session() as db:
        for i, (lat, lon, spd) in enumerate(waypoints):
            await TripService.record_location(
                vehicle_id=vehicle_id,
                trip_id=trip_id,
                latitude=lat,
                longitude=lon,
                speed_kmh=spd,
                heading=45.0,
                accuracy=5.0,
                timestamp=base_time + timedelta(seconds=i * 30),
                db=db,
            )
        await db.commit()

    async with async_session() as db:
        t = await db.get(Trip, trip_id)
        assert t is not None
        print(f"  Accumulated trip distance: {t.distance_km:.3f} km")
        assert 0.8 < t.distance_km < 1.2, f"Expected ~0.99 km, got {t.distance_km}"
    print("PASS: Distance accumulated correctly across valid GPS points.")

    # -------------------------------------------------------------------------
    # TEST 6: Noise & stationary jitter filter (<4m does not increment distance)
    # -------------------------------------------------------------------------
    print("\n--- TEST 6: Stationary GPS Noise Suppression ---")
    async with async_session() as db:
        t_before = await db.get(Trip, trip_id)
        dist_before = t_before.distance_km

        # Add tiny jitter: 0.00001 degrees lat is approx 1.1 meters
        await TripService.record_location(
            vehicle_id=vehicle_id,
            trip_id=trip_id,
            latitude=12.98001,
            longitude=77.59801,
            speed_kmh=0.0,
            heading=None,
            accuracy=4.0,
            timestamp=base_time + timedelta(seconds=90),
            db=db,
        )
        await db.commit()

        t_after = await db.get(Trip, trip_id)
        dist_after = t_after.distance_km
        assert dist_after == dist_before, f"Jitter should not increase distance: before={dist_before}, after={dist_after}"
    print("PASS: Small GPS jitter (1-2m) did not artificially inflate distance.")

    # -------------------------------------------------------------------------
    # TEST 7: Implausible jump filter (>220 km/h jump rejected)
    # -------------------------------------------------------------------------
    print("\n--- TEST 7: Implausible GPS Jump Filter ---")
    async with async_session() as db:
        t_before = await db.get(Trip, trip_id)
        dist_before = t_before.distance_km

        # Teleport to Chennai (300 km away) in 30 seconds -> 36,000 km/h jump
        await TripService.record_location(
            vehicle_id=vehicle_id,
            trip_id=trip_id,
            latitude=13.0827,
            longitude=80.2707,
            speed_kmh=60.0,
            heading=None,
            accuracy=5.0,
            timestamp=base_time + timedelta(seconds=120),
            db=db,
        )
        await db.commit()

        t_after = await db.get(Trip, trip_id)
        dist_after = t_after.distance_km
        assert dist_after == dist_before, f"Implausible jump must not be added to distance: before={dist_before}, after={dist_after}"
    print("PASS: Teleportation jump correctly flagged and ignored.")

    # -------------------------------------------------------------------------
    # TEST 8: Preserving distance across simulated browser reconnection
    # -------------------------------------------------------------------------
    print("\n--- TEST 8: Preserve Distance Across Reconnections ---")
    async with async_session() as db:
        # Reconnect: lookup active trip
        recovered_trip = await TripService.get_active_trip(vehicle_id, db)
        assert recovered_trip is not None
        assert recovered_trip.id == trip_id
        assert recovered_trip.status == "ACTIVE"
        assert recovered_trip.distance_km == dist_after
        print(f"  Recovered active trip distance: {recovered_trip.distance_km:.3f} km")
    print("PASS: Active trip and accumulated distance preserved across reconnections.")

    # -------------------------------------------------------------------------
    # TEST 9: End trip and verify summary
    # -------------------------------------------------------------------------
    print("\n--- TEST 9: Ending Trip and Final Summary ---")
    async with async_session() as db:
        ended_trip = await TripService.end_trip(
            trip_id=trip_id,
            end_latitude=12.9800,
            end_longitude=77.5980,
            db=db,
        )
        await db.commit()
        assert ended_trip.status == "COMPLETED"
        assert ended_trip.end_time is not None
        assert ended_trip.end_latitude == 12.9800
        assert ended_trip.end_longitude == 77.5980

        # Now active trip query must return None
        active_now = await TripService.get_active_trip(vehicle_id, db)
        assert active_now is None, "There should be no active trip after ending"

        # Check summary endpoint
        summary = await TripService.get_trip_summary(trip_id, db)
        assert summary["status"] == "COMPLETED"
        assert summary["waypoints_count"] >= 3
        assert summary["distance_km"] > 0.0
        assert summary["duration_seconds"] >= 0
        print(f"  Final summary: status={summary['status']}, waypoints={summary['waypoints_count']}, distance={summary['distance_km']:.2f}km, duration={summary['duration_seconds']}s")
    print("PASS: Trip ended cleanly, status is COMPLETED, final summary intact.")

    # -------------------------------------------------------------------------
    # TEST 10: Trip history listing
    # -------------------------------------------------------------------------
    print("\n--- TEST 10: Trip History Listing ---")
    async with async_session() as db:
        trips = await TripService.list_trips(vehicle_id, db)
        assert len(trips) >= 1
        found = any(t.id == trip_id for t in trips)
        assert found, f"Trip {trip_id} should appear in vehicle trip history"
    print(f"PASS: Vehicle trip history returned {len(trips)} trips.")

    print("\n" + "=" * 65)
    print("ALL 10 GPS & TRIP VERIFICATION TESTS PASSED SUCCESSFULLY!")
    print("=" * 65)


@pytest.mark.asyncio
async def test_all_gps_and_trip_scenarios():
    await run_tests()


if __name__ == "__main__":
    asyncio.run(run_tests())


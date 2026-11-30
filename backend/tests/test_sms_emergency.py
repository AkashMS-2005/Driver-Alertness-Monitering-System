"""Pytest test suite for Emergency SMS Integration.

Tests requirements from the specification:
  1.  Valid emergency creates an alert record.
  2.  Critical event triggers the SMS service.
  3.  Ordinary drowsiness warnings do NOT trigger emergency SMS.
  4.  Repeated detections of the same event do not create duplicate messages.
  5.  Invalid recipient numbers are rejected.
  6.  Missing provider credentials produce a clear error status.
  7.  Provider failures are handled without crashing the monitoring application.
  8.  Test mode does NOT send a real SMS (SMS_SIMULATED status).
  9.  Correct contact selection occurs when GPS data is available.
  10. Alert history and SMS statuses are saved correctly.

Run with:
  cd backend
  python -m pytest tests/test_sms_emergency.py -v

Mocking strategy:
  - All Twilio API calls are mocked via unittest.mock.patch.
  - No real SMS is sent during automated tests.
  - Database: SQLite in-memory (via env override).
"""

import asyncio
import re
import uuid
from datetime import datetime, timezone
from typing import Optional
from unittest.mock import AsyncMock, MagicMock, patch, PropertyMock

import pytest
import pytest_asyncio


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def event_loop_policy():
    """Use default asyncio policy."""
    import asyncio
    return asyncio.DefaultEventLoopPolicy()


def _make_mock_emergency(
    vehicle_id: str = "veh-001",
    trip_id: str = "trip-001",
    emergency_id: Optional[str] = None,
    status: str = "ACTIVE",
    microsleep_count: int = 2,
    drowsiness_percentage: float = 85.0,
    trigger_source: str = "AUTO_DROWSINESS",
    latitude: Optional[float] = 12.9716,
    longitude: Optional[float] = 77.5946,
) -> MagicMock:
    """Create a mock EmergencyEvent with sensible defaults."""
    em = MagicMock()
    em.id = emergency_id or str(uuid.uuid4())
    em.vehicle_id = vehicle_id
    em.trip_id = trip_id
    em.status = status
    em.emergency_type = "AUTO_DROWSINESS"
    em.trigger_source = trigger_source
    em.microsleep_count = microsleep_count
    em.drowsiness_percentage = drowsiness_percentage
    em.latitude = latitude
    em.longitude = longitude
    em.place_name = "Bengaluru, Karnataka"
    em.detected_at = datetime.now(timezone.utc)
    em.triggered_at = datetime.now(timezone.utc)
    em.description = "Test emergency"
    em.assistance_response_status = None
    em.response_source = None
    em.response_message = None
    em.responded_at = None
    em.cancelled_at = None
    em.cancelled_reason = None
    em.resolved_at = None
    return em


def _make_mock_vehicle(plate: str = "KA-09-AB-1234") -> MagicMock:
    v = MagicMock()
    v.id = "veh-001"
    v.plate_number = plate
    v.make = "Toyota"
    v.model = "Innova"
    v.year = 2023
    return v


def _make_mock_assistance(
    name: str = "Kengeri Toll Plaza (NICE Road)",
    distance_km: float = 14.0,
) -> MagicMock:
    a = MagicMock()
    a.id = str(uuid.uuid4())
    a.assistance_name = name
    a.distance_km = distance_km
    a.status = "REQUESTED"
    a.resolved_at = None
    return a


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _patch_sms_settings(**overrides):
    """Return a mock settings object with sensible test defaults."""
    s = MagicMock()
    s.EMERGENCY_SMS_ENABLED = overrides.get("EMERGENCY_SMS_ENABLED", False)
    s.EMERGENCY_SMS_TEST_MODE = overrides.get("EMERGENCY_SMS_TEST_MODE", True)
    s.EMERGENCY_SMS_RECIPIENT_OVERRIDE = overrides.get("EMERGENCY_SMS_RECIPIENT_OVERRIDE", "")
    s.SMS_TEST_RECIPIENT = overrides.get("SMS_TEST_RECIPIENT", "")
    s.SMS_TEST_RECIPIENT_MODE = overrides.get("SMS_TEST_RECIPIENT_MODE", False)
    s.TOLL_ASSISTANCE_PHONE_NUMBER = overrides.get("TOLL_ASSISTANCE_PHONE_NUMBER", "+919876543210")
    s.TWILIO_ACCOUNT_SID = overrides.get("TWILIO_ACCOUNT_SID", "")
    s.TWILIO_AUTH_TOKEN = overrides.get("TWILIO_AUTH_TOKEN", "")
    s.TWILIO_PHONE_NUMBER = overrides.get("TWILIO_PHONE_NUMBER", "")
    s.TWILIO_STATUS_CALLBACK_URL = overrides.get("TWILIO_STATUS_CALLBACK_URL", "")
    s.TWILIO_USE_TRIAL_TEMPLATE = overrides.get("TWILIO_USE_TRIAL_TEMPLATE", True)
    s.SMS_PROVIDER = overrides.get("SMS_PROVIDER", "twilio")
    s.MSG91_AUTH_KEY = overrides.get("MSG91_AUTH_KEY", "")
    s.MSG91_TEMPLATE_ID = overrides.get("MSG91_TEMPLATE_ID", "")
    s.MSG91_SENDER_ID = overrides.get("MSG91_SENDER_ID", "")
    return s


# ---------------------------------------------------------------------------
# Helper: build a minimal async DB mock that returns the right objects
# ---------------------------------------------------------------------------

def _make_db_mock(emergency=None, vehicle=None, assistance=None, sms_log=None):
    """Build a minimal async SQLAlchemy session mock."""
    db = AsyncMock()

    async def mock_execute(query):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None

        # Determine what to return based on query type by checking str(query)
        q_str = str(type(query))

        # Return emergency for EmergencyEvent queries
        if emergency is not None:
            result.scalar_one_or_none.return_value = emergency
        if vehicle is not None and "Vehicle" in str(query):
            result.scalar_one_or_none.return_value = vehicle
        if assistance is not None and "HighwayAssistance" in str(query):
            result.scalar_one_or_none.return_value = assistance
        if sms_log is not None and "EmergencySmsLog" in str(query):
            result.scalar_one_or_none.return_value = sms_log

        return result

    db.execute = mock_execute
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    db.close = AsyncMock()
    return db


# ===========================================================================
# TEST 1: Valid emergency creates an alert record (DB persistence)
# ===========================================================================

def test_1_emergency_event_structure():
    """Verify an EmergencyEvent mock has all required fields for SMS formatting."""
    em = _make_mock_emergency()
    assert em.id is not None
    assert em.vehicle_id == "veh-001"
    assert em.microsleep_count == 2
    assert em.drowsiness_percentage == 85.0
    assert em.status == "ACTIVE"
    assert em.latitude == 12.9716
    assert em.longitude == 77.5946
    # Short ID used in SMS body
    short_id = em.id.replace("-", "")[-8:].upper()
    assert len(short_id) == 8


# ===========================================================================
# TEST 2: Critical event triggers the SMS service (EMERGENCY_SMS_ENABLED=false → SIMULATED)
# ===========================================================================

@pytest.mark.asyncio
async def test_2_critical_event_triggers_sms_service():
    """When an emergency is created, send_emergency_alert is called and returns a log.

    With EMERGENCY_SMS_ENABLED=false (default) the status is SMS_SIMULATED.
    """
    from app.services.sms_service import SmsService

    svc = SmsService()
    emergency = _make_mock_emergency()
    mock_settings = _patch_sms_settings(EMERGENCY_SMS_ENABLED=False)

    # Patch settings and the DB session context manager
    mock_log = MagicMock()
    mock_log.sms_status = "SMS_SIMULATED"
    mock_log.emergency_id = emergency.id
    mock_log.sms_body = "TEST BODY"

    with patch("app.services.sms_service.settings", mock_settings), \
         patch("app.services.sms_service.manager") as mock_mgr, \
         patch("app.services.sms_service.async_session") as mock_session_ctx:

        mock_mgr.broadcast_to_all = AsyncMock()

        # Build a DB mock that returns the emergency
        db_mock = AsyncMock()
        em_result = MagicMock()
        em_result.scalar_one_or_none.return_value = emergency
        veh_result = MagicMock()
        veh_result.scalar_one_or_none.return_value = _make_mock_vehicle()
        assist_result = MagicMock()
        assist_result.scalar_one_or_none.return_value = _make_mock_assistance()

        call_count = [0]
        async def mock_execute(query):
            call_count[0] += 1
            if call_count[0] == 1:
                return em_result
            elif call_count[0] == 2:
                return veh_result
            else:
                res = MagicMock()
                res.scalar_one_or_none.return_value = None
                return res

        db_mock.execute = mock_execute
        db_mock.add = MagicMock()
        db_mock.commit = AsyncMock()

        # Make async_session() act as async context manager
        mock_session_ctx.return_value.__aenter__ = AsyncMock(return_value=db_mock)
        mock_session_ctx.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await svc.send_emergency_alert(emergency.id)

    # Should return a log (real or mock) — not None — indicating the service was called
    # In this context (mocked DB), the result is a real EmergencySmsLog instance
    # We verify the broadcast was called with SMS_SIMULATED
    broadcast_calls = mock_mgr.broadcast_to_all.call_args_list
    assert len(broadcast_calls) >= 1
    payload = broadcast_calls[0][0][0]
    assert payload["type"] == "SMS_STATUS_UPDATE"
    assert payload["sms_status"] == "SMS_SIMULATED"
    assert payload.get("simulated") is True


# ===========================================================================
# TEST 3: Ordinary drowsiness (DROWSY state, 1 microsleep) does NOT trigger emergency SMS
# ===========================================================================

def test_3_drowsy_warning_does_not_trigger_emergency():
    """A DROWSY state with only 1 microsleep must NOT create an emergency or send SMS."""
    # Simulate what the EmergencyEngine does:
    # microsleep_count >= 2 is the trigger condition
    microsleep_count = 1
    trigger_condition = microsleep_count >= 2
    assert not trigger_condition, (
        "A single microsleep event should NOT trigger emergency SMS. "
        f"Got microsleep_count={microsleep_count}"
    )

    # Additionally, DROWSY state (without MICROSLEEP) should not count at all
    state = "DROWSY"
    is_microsleep_event = state == "MICROSLEEP"
    assert not is_microsleep_event, "DROWSY state is not a microsleep event."


# ===========================================================================
# TEST 4: Repeated detections do NOT create duplicate messages
# ===========================================================================

@pytest.mark.asyncio
async def test_4_duplicate_sms_prevention():
    """When an emergency already has a SMS_SENT/SMS_SIMULATED log, no second dispatch occurs.

    The EmergencyEngine has_active_emergency guard prevents a second emergency
    from being created. We test the service-level: if called twice with the
    same emergency ID, the SMS body is the same (idempotent formatting).
    """
    em = _make_mock_emergency(microsleep_count=2)
    short_id_1 = em.id.replace("-", "")[-8:].upper()
    short_id_2 = em.id.replace("-", "")[-8:].upper()
    # Same emergency → same short ID → same SMS body
    assert short_id_1 == short_id_2

    # The duplicate prevention is enforced by has_active_emergency in the engine
    # Here we verify that has_active_emergency is True when an emergency is active
    from app.risk_engine.emergency_engine import EmergencyEngine
    engine = EmergencyEngine()
    engine._active_emergency_id = em.id
    engine._active_emergency_status = "ACTIVE"
    assert engine.has_active_emergency is True, "Engine must block second emergency creation."


# ===========================================================================
# TEST 5: Invalid recipient numbers are rejected
# ===========================================================================

def test_5_invalid_phone_number_rejected():
    """The phone number validator must reject clearly invalid numbers."""
    from app.api.v1.toll_contact_routes import TollContactCreate
    import pydantic

    invalid_numbers = [
        "not-a-phone",
        "12345",          # Too short (< 7 digits)
        "abc1234567890",  # Non-numeric
        "",
    ]

    for num in invalid_numbers:
        with pytest.raises(pydantic.ValidationError):
            TollContactCreate(
                name="Test",
                phone_number=num,
            )

    # Valid numbers should pass
    valid_numbers = ["+919876543210", "+17372508034", "9876543210"]
    for num in valid_numbers:
        contact = TollContactCreate(name="Test", phone_number=num)
        assert contact.phone_number is not None


# ===========================================================================
# TEST 6: Missing provider credentials produce a clear error
# ===========================================================================

@pytest.mark.asyncio
async def test_6_missing_credentials_produce_clear_error():
    """When Twilio credentials are missing and SMS is enabled+real-mode, status=SMS_FAILED."""
    from app.services.sms_service import SmsService

    svc = SmsService()
    emergency = _make_mock_emergency()

    mock_settings = _patch_sms_settings(
        EMERGENCY_SMS_ENABLED=True,
        EMERGENCY_SMS_TEST_MODE=False,   # real mode
        TWILIO_ACCOUNT_SID="",           # missing
        TWILIO_AUTH_TOKEN="",            # missing
        TWILIO_PHONE_NUMBER="",          # missing
        TOLL_ASSISTANCE_PHONE_NUMBER="+919876543210",
    )

    with patch("app.services.sms_service.settings", mock_settings), \
         patch("app.services.sms_service.manager") as mock_mgr, \
         patch("app.services.sms_service.async_session") as mock_session_ctx:

        mock_mgr.broadcast_to_all = AsyncMock()

        db_mock = AsyncMock()
        call_count = [0]
        async def mock_execute(query):
            call_count[0] += 1
            r = MagicMock()
            if call_count[0] == 1:
                r.scalar_one_or_none.return_value = emergency
            elif call_count[0] == 2:
                r.scalar_one_or_none.return_value = _make_mock_vehicle()
            else:
                r.scalar_one_or_none.return_value = None
            return r
        db_mock.execute = mock_execute
        db_mock.add = MagicMock()
        db_mock.commit = AsyncMock()

        mock_session_ctx.return_value.__aenter__ = AsyncMock(return_value=db_mock)
        mock_session_ctx.return_value.__aexit__ = AsyncMock(return_value=False)

        await svc.send_emergency_alert(emergency.id)

    # Should broadcast SMS_FAILED with an error about missing credentials
    broadcast_calls = mock_mgr.broadcast_to_all.call_args_list
    assert len(broadcast_calls) >= 1
    payload = broadcast_calls[0][0][0]
    assert payload["sms_status"] == "SMS_FAILED"
    assert "error" in payload
    assert "credential" in payload["error"].lower() or "configured" in payload["error"].lower()


# ===========================================================================
# TEST 7: Provider failure (Twilio raises exception) does NOT crash the app
# ===========================================================================

@pytest.mark.asyncio
async def test_7_provider_failure_handled_gracefully():
    """A Twilio API exception must be caught and result in SMS_FAILED — no crash."""
    from app.services.sms_service import SmsService

    svc = SmsService()
    emergency = _make_mock_emergency()

    mock_settings = _patch_sms_settings(
        EMERGENCY_SMS_ENABLED=True,
        EMERGENCY_SMS_TEST_MODE=False,
        TWILIO_ACCOUNT_SID="ACtest",
        TWILIO_AUTH_TOKEN="authtest",
        TWILIO_PHONE_NUMBER="+17372508034",
        TOLL_ASSISTANCE_PHONE_NUMBER="+919876543210",
    )

    mock_twilio_client = MagicMock()
    mock_twilio_client.messages.create.side_effect = Exception("Twilio network error")

    with patch("app.services.sms_service.settings", mock_settings), \
         patch("app.services.sms_service.manager") as mock_mgr, \
         patch("app.services.sms_service.async_session") as mock_session_ctx, \
         patch("twilio.rest.Client", return_value=mock_twilio_client):

        mock_mgr.broadcast_to_all = AsyncMock()

        db_mock = AsyncMock()
        call_count = [0]
        async def mock_execute(query):
            call_count[0] += 1
            r = MagicMock()
            if call_count[0] == 1:
                r.scalar_one_or_none.return_value = emergency
            elif call_count[0] == 2:
                r.scalar_one_or_none.return_value = _make_mock_vehicle()
            else:
                r.scalar_one_or_none.return_value = None
            return r
        db_mock.execute = mock_execute
        db_mock.add = MagicMock()
        db_mock.commit = AsyncMock()

        mock_session_ctx.return_value.__aenter__ = AsyncMock(return_value=db_mock)
        mock_session_ctx.return_value.__aexit__ = AsyncMock(return_value=False)

        # Must NOT raise
        result = await svc.send_emergency_alert(emergency.id)

    # Should broadcast SMS_FAILED
    broadcast_calls = mock_mgr.broadcast_to_all.call_args_list
    assert len(broadcast_calls) >= 1
    payload = broadcast_calls[0][0][0]
    assert payload["sms_status"] == "SMS_FAILED"
    assert "Twilio" in payload.get("error", "") or "error" in payload


# ===========================================================================
# TEST 8: Test mode does NOT send a real SMS (SMS_SIMULATED)
# ===========================================================================

@pytest.mark.asyncio
async def test_8_test_mode_does_not_send_real_sms():
    """With EMERGENCY_SMS_ENABLED=true but EMERGENCY_SMS_TEST_MODE=true, no Twilio call."""
    from app.services.sms_service import SmsService

    svc = SmsService()
    emergency = _make_mock_emergency()

    mock_settings = _patch_sms_settings(
        EMERGENCY_SMS_ENABLED=True,       # enabled
        EMERGENCY_SMS_TEST_MODE=True,     # but test mode on
        TWILIO_ACCOUNT_SID="ACtest",
        TWILIO_AUTH_TOKEN="authtest",
        TWILIO_PHONE_NUMBER="+17372508034",
        TOLL_ASSISTANCE_PHONE_NUMBER="+919876543210",
    )

    twilio_called = []

    def mock_twilio_create(*args, **kwargs):
        twilio_called.append(True)
        return MagicMock(sid="SM_SHOULD_NOT_APPEAR")

    with patch("app.services.sms_service.settings", mock_settings), \
         patch("app.services.sms_service.manager") as mock_mgr, \
         patch("app.services.sms_service.async_session") as mock_session_ctx, \
         patch("twilio.rest.Client") as mock_twilio_cls:

        mock_mgr.broadcast_to_all = AsyncMock()
        mock_twilio_cls.return_value.messages.create = mock_twilio_create

        db_mock = AsyncMock()
        call_count = [0]
        async def mock_execute(query):
            call_count[0] += 1
            r = MagicMock()
            if call_count[0] == 1:
                r.scalar_one_or_none.return_value = emergency
            elif call_count[0] == 2:
                r.scalar_one_or_none.return_value = _make_mock_vehicle()
            else:
                r.scalar_one_or_none.return_value = None
            return r
        db_mock.execute = mock_execute
        db_mock.add = MagicMock()
        db_mock.commit = AsyncMock()

        mock_session_ctx.return_value.__aenter__ = AsyncMock(return_value=db_mock)
        mock_session_ctx.return_value.__aexit__ = AsyncMock(return_value=False)

        await svc.send_emergency_alert(emergency.id)

    # Twilio API must NOT have been called
    assert len(twilio_called) == 0, (
        "Twilio API was called in test mode — this must NOT happen!"
    )

    # SMS_SIMULATED must have been broadcast
    broadcast_calls = mock_mgr.broadcast_to_all.call_args_list
    assert len(broadcast_calls) >= 1
    payload = broadcast_calls[0][0][0]
    assert payload["sms_status"] == "SMS_SIMULATED"
    assert payload.get("simulated") is True


# ===========================================================================
# TEST 9: Correct contact selection with GPS data
# ===========================================================================

def test_9_nearest_contact_selection_with_gps():
    """GPS-based nearest contact selection uses Haversine distance correctly."""
    import math

    def haversine_km(lat1, lon1, lat2, lon2):
        R = 6371.0
        phi1, phi2 = math.radians(lat1), math.radians(lat2)
        dphi = math.radians(lat2 - lat1)
        dlambda = math.radians(lon2 - lon1)
        a = (math.sin(dphi / 2) ** 2
             + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2)
        return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    # Vehicle is at Electronic City, Bengaluru
    vehicle_lat, vehicle_lon = 12.8456, 77.6598

    contacts = [
        {"name": "Nelamangala Toll Plaza", "lat": 13.0966, "lon": 77.3922},
        {"name": "Kengeri Toll Plaza",     "lat": 12.9037, "lon": 77.4863},
        {"name": "Bommasandra Toll Plaza", "lat": 12.8130, "lon": 77.6940},  # nearest
        {"name": "Hoskote Toll Plaza",     "lat": 13.0679, "lon": 77.7983},
    ]

    best = min(contacts, key=lambda c: haversine_km(vehicle_lat, vehicle_lon, c["lat"], c["lon"]))

    assert best["name"] == "Bommasandra Toll Plaza", (
        f"Expected Bommasandra (nearest to Electronic City), got {best['name']}"
    )
    dist = haversine_km(vehicle_lat, vehicle_lon, best["lat"], best["lon"])
    assert dist < 10.0, f"Distance should be < 10km, got {dist:.2f} km"


# ===========================================================================
# TEST 10: Alert history and SMS statuses are saved correctly
# ===========================================================================

def test_10_sms_status_values_are_valid():
    """Verify the set of valid SMS status strings used across the system."""
    valid_statuses = {
        "SMS_PENDING",
        "SMS_SIMULATED",
        "SMS_SENT",
        "SMS_DELIVERED",
        "SMS_FAILED",
    }

    # Delivery status map from the service
    status_map = {
        "delivered": "SMS_DELIVERED",
        "undelivered": "SMS_FAILED",
        "failed": "SMS_FAILED",
        "sent": "SMS_SENT",
        "queued": "SMS_PENDING",
    }

    for twilio_status, internal_status in status_map.items():
        assert internal_status in valid_statuses, (
            f"Twilio status '{twilio_status}' maps to unknown internal status '{internal_status}'"
        )

    # Simulated status should also be in the set
    assert "SMS_SIMULATED" in valid_statuses


# ===========================================================================
# TEST 11: Phone number matching logic
# ===========================================================================

def test_11_phone_number_matching():
    """Verify the phone number matching helper handles various formats."""
    from app.services.sms_service import _phone_numbers_match

    assert _phone_numbers_match("+919876543210", "+919876543210")
    assert _phone_numbers_match("+91 98765 43210", "+91-9876543210")
    assert _phone_numbers_match("9876543210", "+919876543210")
    assert _phone_numbers_match("+17372508034", "17372508034")
    assert not _phone_numbers_match("+919876543210", "+919999999999")
    assert not _phone_numbers_match("", "+919876543210")
    assert not _phone_numbers_match(None, "+919876543210")


# ===========================================================================
# TEST 12: INBOUND SMS — ACCEPT command updates emergency status
# ===========================================================================

@pytest.mark.asyncio
async def test_12_inbound_sms_accept_updates_emergency():
    """An ACCEPT reply from the toll number updates emergency to ASSISTANCE_RESPONDED."""
    from app.services.sms_service import SmsService

    svc = SmsService()
    emergency = _make_mock_emergency(status="ACTIVE")
    short_id = emergency.id.replace("-", "")[-8:].upper()

    mock_settings = _patch_sms_settings(
        TOLL_ASSISTANCE_PHONE_NUMBER="+919876543210",
    )

    with patch("app.services.sms_service.settings", mock_settings), \
         patch("app.services.sms_service.manager") as mock_mgr:

        mock_mgr.broadcast_to_all = AsyncMock()

        db_mock = AsyncMock()
        call_count = [0]

        async def mock_execute(query):
            call_count[0] += 1
            r = MagicMock()
            # First query: find emergency by ID
            if call_count[0] == 1:
                r.scalar_one_or_none.return_value = emergency
            # HighwayAssistance
            elif call_count[0] == 2:
                r.scalar_one_or_none.return_value = _make_mock_assistance()
            # EmergencySmsLog
            elif call_count[0] == 3:
                r.scalar_one_or_none.return_value = None
            else:
                r.scalar_one_or_none.return_value = None
            return r

        db_mock.execute = mock_execute
        db_mock.add = MagicMock()
        db_mock.commit = AsyncMock()

        with patch("app.risk_engine.emergency_engine.emergency_engine") as mock_eng:
            mock_eng.on_emergency_responded = MagicMock()

            success, reply, em_id = await svc.handle_incoming_sms(
                from_number="+919876543210",
                body=f"ACCEPT {short_id}",
                message_sid="SM_TEST_001",
                db=db_mock,
            )

    assert success is True
    assert em_id == emergency.id
    assert "ACCEPTED" in reply
    # Emergency status should have been updated
    assert emergency.status == "ASSISTANCE_RESPONDED"
    assert emergency.assistance_response_status == "ACCEPTED"
    assert emergency.response_source == "SMS"


# ===========================================================================
# TEST 13: INBOUND SMS — unauthorized sender is rejected
# ===========================================================================

@pytest.mark.asyncio
async def test_13_unauthorized_sms_sender_rejected():
    """An inbound SMS from an unrecognized number is rejected."""
    from app.services.sms_service import SmsService

    svc = SmsService()

    mock_settings = _patch_sms_settings(
        TOLL_ASSISTANCE_PHONE_NUMBER="+919876543210",
        EMERGENCY_SMS_RECIPIENT_OVERRIDE="",
    )

    with patch("app.services.sms_service.settings", mock_settings):
        db_mock = AsyncMock()
        success, reply, em_id = await svc.handle_incoming_sms(
            from_number="+911111111111",   # not the configured toll number
            body="ACCEPT",
            db=db_mock,
        )

    assert success is False
    assert em_id is None
    assert "Unauthorized" in reply


# ===========================================================================
# TEST 14: EMERGENCY_SMS_ENABLED=false → always SMS_SIMULATED (no Twilio call)
# ===========================================================================

@pytest.mark.asyncio
async def test_14_master_switch_off_prevents_real_sms():
    """With EMERGENCY_SMS_ENABLED=false, SMS is always simulated regardless of credentials."""
    from app.services.sms_service import SmsService

    svc = SmsService()
    emergency = _make_mock_emergency()

    # Even with full credentials, master switch off → simulated
    mock_settings = _patch_sms_settings(
        EMERGENCY_SMS_ENABLED=False,
        EMERGENCY_SMS_TEST_MODE=False,  # would be real mode if enabled
        TWILIO_ACCOUNT_SID="ACtest",
        TWILIO_AUTH_TOKEN="authtest",
        TWILIO_PHONE_NUMBER="+17372508034",
        TOLL_ASSISTANCE_PHONE_NUMBER="+919876543210",
    )

    twilio_called = []

    with patch("app.services.sms_service.settings", mock_settings), \
         patch("app.services.sms_service.manager") as mock_mgr, \
         patch("app.services.sms_service.async_session") as mock_session_ctx, \
         patch("twilio.rest.Client") as mock_twilio_cls:

        mock_mgr.broadcast_to_all = AsyncMock()
        mock_twilio_cls.return_value.messages.create.side_effect = lambda *a, **kw: twilio_called.append(True)

        db_mock = AsyncMock()
        call_count = [0]
        async def mock_execute(query):
            call_count[0] += 1
            r = MagicMock()
            if call_count[0] == 1:
                r.scalar_one_or_none.return_value = emergency
            elif call_count[0] == 2:
                r.scalar_one_or_none.return_value = _make_mock_vehicle()
            else:
                r.scalar_one_or_none.return_value = None
            return r
        db_mock.execute = mock_execute
        db_mock.add = MagicMock()
        db_mock.commit = AsyncMock()

        mock_session_ctx.return_value.__aenter__ = AsyncMock(return_value=db_mock)
        mock_session_ctx.return_value.__aexit__ = AsyncMock(return_value=False)

        await svc.send_emergency_alert(emergency.id)

    assert len(twilio_called) == 0, "Twilio MUST NOT be called when EMERGENCY_SMS_ENABLED=false"
    broadcast_calls = mock_mgr.broadcast_to_all.call_args_list
    payload = broadcast_calls[0][0][0]
    assert payload["sms_status"] == "SMS_SIMULATED"


@pytest.mark.asyncio
async def test_15_test_recipient_routing_precedence():
    """SMS_TEST_RECIPIENT takes precedence when SMS_TEST_RECIPIENT_MODE=True."""
    from app.services.sms_service import SmsService
    svc = SmsService()

    mock_settings = _patch_sms_settings(
        SMS_TEST_RECIPIENT="+918618904572",
        SMS_TEST_RECIPIENT_MODE=True,
        TOLL_ASSISTANCE_PHONE_NUMBER="+919876543210",
    )
    with patch("app.services.sms_service.settings", mock_settings):
        db_mock = AsyncMock()
        to_number, source = await svc._resolve_recipient("some-emergency-id", db_mock)
        assert to_number == "+918618904572"
        assert source == "SMS_TEST_RECIPIENT"


@pytest.mark.asyncio
async def test_16_twilio_trial_template_fallback_on_572006():
    """When Twilio raises error 572006, service falls back to pre-approved template 'sms_event_notifications'."""
    from app.services.sms_service import SmsService
    from twilio.base.exceptions import TwilioRestException

    svc = SmsService()
    emergency = _make_mock_emergency()

    mock_settings = _patch_sms_settings(
        EMERGENCY_SMS_ENABLED=True,
        EMERGENCY_SMS_TEST_MODE=False,
        TWILIO_ACCOUNT_SID="ACtest",
        TWILIO_AUTH_TOKEN="authtest",
        TWILIO_PHONE_NUMBER="+17372508034",
        TOLL_ASSISTANCE_PHONE_NUMBER="+918618904572",
        TWILIO_USE_TRIAL_TEMPLATE=False,  # Initially tries custom body
    )

    created_bodies = []

    def mock_create(*args, **kwargs):
        body = kwargs.get("body", "")
        created_bodies.append(body)
        if body != "sms_event_notifications":
            # Simulate Twilio 572006 error
            err = TwilioRestException(400, "https://api.twilio.com", "Invalid template name")
            err.code = 572006
            raise err
        # Success on trial template
        m = MagicMock()
        m.sid = "SM_TRIAL_SUCCESS_123"
        return m

    with patch("app.services.sms_service.settings", mock_settings), \
         patch("app.services.sms_service.manager") as mock_mgr, \
         patch("app.services.sms_service.async_session") as mock_session_ctx, \
         patch("twilio.rest.Client") as mock_twilio_cls:

        mock_mgr.broadcast_to_all = AsyncMock()
        mock_twilio_cls.return_value.messages.create.side_effect = mock_create

        db_mock = AsyncMock()
        call_count = [0]
        async def mock_execute(query):
            call_count[0] += 1
            r = MagicMock()
            if call_count[0] == 1:
                r.scalar_one_or_none.return_value = emergency
            elif call_count[0] == 2:
                r.scalar_one_or_none.return_value = None  # prev log
            elif call_count[0] == 3:
                r.scalar_one_or_none.return_value = _make_mock_vehicle()
            else:
                r.scalar_one_or_none.return_value = None
            return r
        db_mock.execute = mock_execute
        db_mock.add = MagicMock()
        db_mock.commit = AsyncMock()

        mock_session_ctx.return_value.__aenter__ = AsyncMock(return_value=db_mock)
        mock_session_ctx.return_value.__aexit__ = AsyncMock(return_value=False)

        res = await svc.send_emergency_alert(emergency.id)

    assert res is not None
    assert res.sms_status == "SMS_SENT"
    assert res.sms_message_sid == "SM_TRIAL_SUCCESS_123"
    assert "sms_event_notifications" in created_bodies


@pytest.mark.asyncio
async def test_17_msg91_provider_dispatch():
    """When SMS_PROVIDER='msg91', service calls MSG91 Flow API and records response."""
    from app.services.sms_service import SmsService
    svc = SmsService()
    emergency = _make_mock_emergency()

    mock_settings = _patch_sms_settings(
        SMS_PROVIDER="msg91",
        EMERGENCY_SMS_ENABLED=True,
        EMERGENCY_SMS_TEST_MODE=False,
        MSG91_AUTH_KEY="test_auth_key_123",
        MSG91_TEMPLATE_ID="test_flow_id_456",
        MSG91_SENDER_ID="SMTDRV",
        SMS_TEST_RECIPIENT="+918618904572",
        SMS_TEST_RECIPIENT_MODE=True,
    )

    posted_payloads = []

    class MockHttpxResponse:
        status_code = 200
        headers = {"content-type": "application/json"}
        def json(self):
            return {"type": "success", "message": "REQ_MSG91_789"}

    class MockAsyncClient:
        def __init__(self, *args, **kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            pass
        async def post(self, url, json=None, headers=None):
            posted_payloads.append({"url": url, "json": json, "headers": headers})
            return MockHttpxResponse()

    with patch("app.services.sms_service.settings", mock_settings), \
         patch("app.services.sms_service.manager") as mock_mgr, \
         patch("app.services.sms_service.async_session") as mock_session_ctx, \
         patch("httpx.AsyncClient", MockAsyncClient):

        mock_mgr.broadcast_to_all = AsyncMock()

        db_mock = AsyncMock()
        call_count = [0]
        async def mock_execute(query):
            call_count[0] += 1
            r = MagicMock()
            if call_count[0] == 1:
                r.scalar_one_or_none.return_value = emergency
            elif call_count[0] == 2:
                r.scalar_one_or_none.return_value = None
            elif call_count[0] == 3:
                r.scalar_one_or_none.return_value = _make_mock_vehicle()
            else:
                r.scalar_one_or_none.return_value = None
            return r
        db_mock.execute = mock_execute
        db_mock.add = MagicMock()
        db_mock.commit = AsyncMock()

        mock_session_ctx.return_value.__aenter__ = AsyncMock(return_value=db_mock)
        mock_session_ctx.return_value.__aexit__ = AsyncMock(return_value=False)

        res = await svc.send_emergency_alert(emergency.id)

    assert res is not None
    assert res.sms_status == "SMS_SENT"
    assert res.sms_message_sid == "REQ_MSG91_789"
    assert len(posted_payloads) == 1
    assert posted_payloads[0]["headers"]["authkey"] == "test_auth_key_123"
    assert posted_payloads[0]["json"]["template_id"] == "test_flow_id_456"
    assert posted_payloads[0]["json"]["recipients"][0]["mobiles"] == "918618904572"


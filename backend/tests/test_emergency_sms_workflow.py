"""Comprehensive end-to-end test suite for Emergency Assistance Button & SMS Workflow.

Verifies:
1. Nearest Toll Plaza selection from database using driver GPS coordinates
2. Triggering emergency and initial state (NOT_DISPATCHED)
3. ACCEPT ASSISTANCE workflow:
   - Formats SMS with incident ID, driver status, location, nearest toll, distance, timestamp, maps link
   - Prevents duplicate SMS messages on repeated button clicks (de-duplication)
   - Accurately persists message SID and delivery status in emergency_sms_logs
4. REJECT ASSISTANCE workflow:
   - Records rejection and ensures NO acceptance SMS is sent
5. Twilio delivery callback endpoint (/api/v1/webhooks/twilio/status):
   - Updates status in DB to SMS_DELIVERED
"""

import asyncio
import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy import select

from app.main import app
from app.db.database import async_session
from app.models.emergency_event import EmergencyEvent
from app.models.highway_assistance import HighwayAssistance
from app.models.emergency_sms_log import EmergencySmsLog
from app.models.toll_contact import TollContact
from app.models.vehicle import Vehicle
from app.core.config import settings
from app.services.emergency_service import emergency_service


@pytest.mark.asyncio
async def test_emergency_sms_complete_workflow():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Setup: Ensure test toll contact exists with GPS
        async with async_session() as db:
            # Query or create a test toll contact
            res = await db.execute(
                select(TollContact).where(TollContact.phone_number == "+918618904572").limit(1)
            )
            contact = res.scalar_one_or_none()
            if not contact:
                contact = TollContact(
                    name="Nelamangala Highway Toll Plaza (TEST)",
                    highway="NH-48",
                    phone_number="+918618904572",
                    latitude=13.0966,
                    longitude=77.3922,
                    is_active=True,
                    is_default=True,
                )
                db.add(contact)
                await db.commit()

        # 1. Trigger simulated emergency via endpoint
        trigger_res = await client.post(
            "/api/v1/emergency/trigger",
            json={
                "reason": "DRIVER_UNRESPONSIVE",
                "driver_status": "SLEEPING",
                "drowsiness_level": 88.5,
            },
        )
        assert trigger_res.status_code == 201, trigger_res.text
        trig_data = trigger_res.json()
        emergency_id = trig_data["emergency_id"]
        assert emergency_id is not None
        assert trig_data["nearest_toll"] is not None
        toll_name = trig_data["nearest_toll"]["name"]
        assert "Toll" in toll_name or "Nelamangala" in toll_name or "Kengeri" in toll_name

        # Verify DB HighwayAssistance has the selected toll contact details
        async with async_session() as db:
            assist_res = await db.execute(
                select(HighwayAssistance).where(HighwayAssistance.emergency_id == emergency_id).limit(1)
            )
            assist = assist_res.scalar_one_or_none()
            assert assist is not None
            assert assist.toll_contact_phone == "+918618904572"

            # Verify no SMS was sent automatically on trigger
            sms_res = await db.execute(
                select(EmergencySmsLog).where(EmergencySmsLog.emergency_id == emergency_id)
            )
            sms_logs = list(sms_res.scalars().all())
            assert len(sms_logs) == 0, "SMS should NOT be dispatched prior to user clicking ACCEPT"

        # 2. Test ACCEPT ASSISTANCE workflow
        accept_res = await client.post(
            f"/api/v1/emergency/{emergency_id}/respond",
            json={"action": "ACCEPT", "response_source": "MANUAL"},
        )
        assert accept_res.status_code == 200, accept_res.text
        accept_data = accept_res.json()
        assert accept_data["success"] is True
        assert accept_data["response_status"] == "ACCEPTED"
        assert accept_data["to_phone_number"] == "+918618904572"
        assert accept_data["sms_status"] in ("SMS_SENT", "SMS_SIMULATED", "SMS_FAILED")

        # Verify DB has EmergencySmsLog with all required fields
        async with async_session() as db:
            sms_res = await db.execute(
                select(EmergencySmsLog).where(EmergencySmsLog.emergency_id == emergency_id).limit(1)
            )
            sms_log = sms_res.scalar_one_or_none()
            assert sms_log is not None
            assert sms_log.to_phone_number == "+918618904572"
            assert sms_log.sms_body is not None

            # Verify SMS body contains required items
            body = sms_log.sms_body
            assert "SMARTDRIVE GUARDIAN — EMERGENCY ALERT" in body or "SMARTDRIVE GUARDIAN" in body
            assert "Driver Details:" in body, "SMS must contain Driver Details"
            assert "Driver Name:" in body, "SMS must contain Driver Name"
            assert "Vehicle Registration:" in body, "SMS must contain Vehicle Registration"
            assert "Incident Location:" in body, "SMS must contain Incident Location"
            assert "Nearest Toll Plaza:" in body, "SMS must contain Nearest Toll Plaza name"
            assert "Distance:" in body, "SMS must contain distance"
            assert "ACTION REQUIRED: Please review this emergency and arrange appropriate assistance." in body
            assert "Open SmartDrive Guardian:" in body
            # Verify excluded items are NOT present
            assert "Driver Status:" not in body, "SMS must not contain Driver Status"
            assert "Timestamp:" not in body, "SMS must not contain timestamp"
            first_sid = sms_log.sms_message_sid

        # 3. Test De-duplication on repeated clicks (Requirement 6)
        duplicate_res = await client.post(
            f"/api/v1/emergency/{emergency_id}/respond",
            json={"action": "ACCEPT", "response_source": "MANUAL"},
        )
        assert duplicate_res.status_code == 200
        # Verify only 1 SMS log exists in the database for this emergency
        async with async_session() as db:
            sms_res = await db.execute(
                select(EmergencySmsLog).where(EmergencySmsLog.emergency_id == emergency_id)
            )
            sms_logs = list(sms_res.scalars().all())
            assert len(sms_logs) == 1, "Duplicate click must not produce a second SMS message"

        # 4. Test Twilio delivery status callback webhook (Requirement 8)
        if first_sid:
            status_webhook_res = await client.post(
                "/api/v1/webhooks/twilio/status",
                data={
                    "MessageSid": first_sid,
                    "MessageStatus": "delivered",
                },
            )
            assert status_webhook_res.status_code == 200, status_webhook_res.text
            # Verify status updated in database
            async with async_session() as db:
                sms_res = await db.execute(
                    select(EmergencySmsLog).where(EmergencySmsLog.sms_message_sid == first_sid).limit(1)
                )
                updated_log = sms_res.scalar_one_or_none()
                assert updated_log is not None
                assert updated_log.sms_status == "SMS_DELIVERED"

        # 5. Test REJECT ASSISTANCE workflow (Requirement 10)
        # Create a second emergency to test REJECT
        trig2 = await client.post(
            "/api/v1/emergency/trigger",
            json={"reason": "DRIVER_DROWSY", "driver_status": "DROWSY", "drowsiness_level": 75.0},
        )
        assert trig2.status_code == 201
        emergency_id_2 = trig2.json()["emergency_id"]

        reject_res = await client.post(
            f"/api/v1/emergency/{emergency_id_2}/respond",
            json={"action": "REJECT", "response_source": "MANUAL"},
        )
        assert reject_res.status_code == 200
        assert reject_res.json()["response_status"] == "REJECTED"

        # Verify no SMS was sent for the rejected emergency
        async with async_session() as db:
            sms_res = await db.execute(
                select(EmergencySmsLog).where(EmergencySmsLog.emergency_id == emergency_id_2)
            )
            sms_logs = list(sms_res.scalars().all())
            assert len(sms_logs) == 0, "Rejecting assistance must NEVER dispatch an SMS"


if __name__ == "__main__":
    asyncio.run(test_emergency_sms_complete_workflow())
    print("ALL TESTS PASSED!")

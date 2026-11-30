"""SMS Service — handles outbound emergency alerts and inbound replies via Twilio.

Test-mode behaviour:
  When EMERGENCY_SMS_ENABLED=false OR EMERGENCY_SMS_TEST_MODE=true:
    - The SMS body is fully formatted and logged.
    - The message is persisted in the DB with status SMS_SIMULATED.
    - No API call is made to Twilio.
    - The dashboard is notified via WebSocket with sms_status=SMS_SIMULATED.

Real SMS behaviour (EMERGENCY_SMS_ENABLED=true, EMERGENCY_SMS_TEST_MODE=false):
    - Twilio REST API is called in an asyncio worker thread.
    - Status is tracked via Twilio's StatusCallback webhook.
    - Delivery status is updated from SMS_SENT → SMS_DELIVERED / SMS_FAILED.

Recipient selection:
  Priority order:
    1. If EMERGENCY_SMS_RECIPIENT_OVERRIDE is set → use that number (useful for
       real-number testing without contacting actual toll plazas).
    2. If a TollContact record is linked to the emergency's HighwayAssistance
       record → use that contact's phone number.
    3. Fall back to TOLL_ASSISTANCE_PHONE_NUMBER env var (legacy behaviour).
    4. If none of the above is configured → log failure, persist SMS_FAILED.

⚠️  PROTOTYPE DISCLAIMER:
  This system is a prototype for academic demonstration. Real emergency
  response requires verified contacts, operational agreements, and field
  testing. Do not claim this has reached a human operator until confirmed
  by delivery receipt AND an actual human acknowledgement.
"""

import asyncio
import logging
import re
from datetime import datetime, timezone
from typing import Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.database import async_session
from app.models.emergency_event import EmergencyEvent
from app.models.highway_assistance import HighwayAssistance
from app.models.vehicle import Vehicle
from app.models.emergency_sms_log import EmergencySmsLog
from app.websocket.connection_manager import manager

logger = logging.getLogger("smartdrive")


def _normalize_phone(num: str | None) -> str:
    """Normalize phone number to digits only (strip spaces, +, -, (, ))."""
    if not num:
        return ""
    return re.sub(r"\D", "", num)


def _phone_numbers_match(num1: str | None, num2: str | None) -> bool:
    """Check if two phone numbers match, allowing for country code prefixes."""
    d1 = _normalize_phone(num1)
    d2 = _normalize_phone(num2)
    if not d1 or not d2:
        return False
    if d1 == d2:
        return True
    # Match last 10 digits (standard for mobile numbers in India/US)
    if len(d1) >= 10 and len(d2) >= 10 and d1[-10:] == d2[-10:]:
        return True
    return False


def _validate_e164_phone(number: str) -> bool:
    """Return True if number looks like a valid phone number (E.164 or local)."""
    stripped = re.sub(r"[\s\-\(\)]", "", number)
    return bool(re.match(r"^\+?[0-9]{7,15}$", stripped))


class SmsService:
    """Service to send SMS alerts to highway assistance and process incoming replies."""

    # ------------------------------------------------------------------
    # Resolve recipient phone number for an emergency
    # ------------------------------------------------------------------

    async def _resolve_recipient(
        self, emergency_id: str, db: AsyncSession
    ) -> Tuple[str | None, str]:
        """Determine the SMS recipient number and describe the source.

        Priority order:
          1. EMERGENCY_SMS_RECIPIENT_OVERRIDE (env override for testing)
          2. TollContact registered phone number from HighwayAssistance
          3. TOLL_ASSISTANCE_PHONE_NUMBER from .env
          4. Registered Owner phone number (emergency safety fallback)
        """
        # 1. Configured Test Recipient Mode (SMS_TEST_RECIPIENT or EMERGENCY_SMS_RECIPIENT_OVERRIDE)
        raw_test = getattr(settings, "SMS_TEST_RECIPIENT", "")
        test_recip = raw_test.strip() if isinstance(raw_test, str) else ""

        raw_override = getattr(settings, "EMERGENCY_SMS_RECIPIENT_OVERRIDE", "")
        override = raw_override.strip() if isinstance(raw_override, str) else ""

        raw_mode = getattr(settings, "SMS_TEST_RECIPIENT_MODE", False)
        test_mode_on = bool(raw_mode) if isinstance(raw_mode, bool) else False

        target_test_num = test_recip or override
        if (test_mode_on or override) and target_test_num:
            if not _validate_e164_phone(target_test_num):
                logger.warning(
                    f"[SMS] Configured test recipient '{target_test_num}' is not a valid E.164 phone number."
                )
                return None, "TEST_RECIPIENT_INVALID"
            return target_test_num, "SMS_TEST_RECIPIENT"

        # 2. TollContact phone number linked to the emergency's HighwayAssistance
        try:
            from app.models.highway_assistance import HighwayAssistance
            from app.models.toll_contact import TollContact
            assist_res = await db.execute(
                select(HighwayAssistance)
                .where(HighwayAssistance.emergency_id == emergency_id)
                .limit(1)
            )
            assist = assist_res.scalar_one_or_none()
            if assist:
                # If toll_contact_phone is directly recorded on HighwayAssistance
                if assist.toll_contact_phone and _validate_e164_phone(assist.toll_contact_phone):
                    if not assist.toll_contact_phone.startswith("+91123456"):
                        return assist.toll_contact_phone, f"TOLL_CONTACT:{assist.assistance_name or 'Toll Plaza'}"

                # If toll_contact_id is recorded
                if assist.toll_contact_id:
                    c_res = await db.execute(
                        select(TollContact).where(TollContact.id == assist.toll_contact_id)
                    )
                    contact = c_res.scalar_one_or_none()
                    if contact and contact.phone_number and _validate_e164_phone(contact.phone_number):
                        if not contact.phone_number.startswith("+91123456"):
                            return contact.phone_number, f"TOLL_CONTACT_DB:{contact.name}"

                # Match by assistance_name prefix
                if assist.assistance_name:
                    clean_name = assist.assistance_name.split("(")[0].strip()
                    c_res = await db.execute(
                        select(TollContact)
                        .where(
                            TollContact.name.ilike(f"%{clean_name}%"),
                            TollContact.is_active == True,
                        )
                        .limit(1)
                    )
                    contact = c_res.scalar_one_or_none()
                    if contact and contact.phone_number and _validate_e164_phone(contact.phone_number):
                        if not contact.phone_number.startswith("+91123456"):
                            return contact.phone_number, f"TOLL_CONTACT_DB:{contact.name}"
        except Exception as e:
            logger.debug(f"[SMS] TollContact recipient lookup error: {e}")

        # 3. TOLL_ASSISTANCE_PHONE_NUMBER from .env
        fallback = settings.TOLL_ASSISTANCE_PHONE_NUMBER
        if fallback and fallback.strip():
            clean_fallback = fallback.strip()
            if _validate_e164_phone(clean_fallback):
                return clean_fallback, "ENV_TOLL_ASSISTANCE_PHONE_NUMBER"

        # 4. Registered Owner phone number fallback
        try:
            from app.models.owner import Owner
            em_res = await db.execute(select(EmergencyEvent).where(EmergencyEvent.id == emergency_id))
            em = em_res.scalar_one_or_none()
            owner = None
            if em and em.owner_id:
                own_res = await db.execute(select(Owner).where(Owner.id == em.owner_id))
                owner = own_res.scalar_one_or_none()
            if not owner and em and em.vehicle_id:
                veh_res = await db.execute(select(Vehicle).where(Vehicle.id == em.vehicle_id))
                veh = veh_res.scalar_one_or_none()
                if veh and veh.owner_id:
                    own_res = await db.execute(select(Owner).where(Owner.id == veh.owner_id))
                    owner = own_res.scalar_one_or_none()
            if not owner:
                own_res = await db.execute(select(Owner).where(Owner.phone != None).limit(1))
                owner = own_res.scalar_one_or_none()

            if owner and owner.phone and owner.phone.strip():
                clean_num = owner.phone.strip().replace(" ", "").replace("-", "")
                if not clean_num.startswith("+") and len(clean_num) == 10:
                    clean_num = f"+91{clean_num}"
                if _validate_e164_phone(clean_num):
                    return clean_num, f"REGISTERED_OWNER:{owner.name or 'Owner'}"
        except Exception as e:
            logger.debug(f"[SMS] Owner phone lookup fallback failed: {e}")

        return None, "NOT_CONFIGURED"


    # ------------------------------------------------------------------
    # Main outbound SMS dispatch
    # ------------------------------------------------------------------

    async def send_emergency_alert(self, emergency_id: str) -> Optional[EmergencySmsLog]:
        """Format and send emergency alert SMS to the configured or nearest recipient.

        Behaviour is governed by:
          EMERGENCY_SMS_ENABLED    — master on/off switch
          EMERGENCY_SMS_TEST_MODE  — simulate only (no carrier call)
        """
        import uuid
        import time as _t
        t_trigger = _t.perf_counter()
        try:
            async with async_session() as db:
                # 1. Fetch Emergency record
                em_res = await db.execute(
                    select(EmergencyEvent).where(EmergencyEvent.id == emergency_id)
                )
                emergency = em_res.scalar_one_or_none()
                if not emergency:
                    logger.error(f"[SMS] Emergency {emergency_id} not found for SMS alert.")
                    return None

                def _log_benchmark(log_obj):
                    import os
                    if os.environ.get("DAMS_BENCHMARK", "").strip().lower() in ("1", "true", "yes") and log_obj:
                        try:
                            from benchmark.instrumentation import sms_logger
                            sms_logger.log(
                                emergency_id=emergency.id,
                                t_trigger=t_trigger,
                                t_accepted=_t.perf_counter(),
                                status=log_obj.sms_status,
                                provider=log_obj.provider or "twilio",
                                sid=log_obj.sms_message_sid or "",
                                is_simulated=(log_obj.sms_status == "SMS_SIMULATED"),
                                error=log_obj.error_message or "",
                            )
                        except Exception:
                            pass

                # De-duplication check: check if an SMS was already sent for this emergency
                prev_res = await db.execute(
                    select(EmergencySmsLog)
                    .where(EmergencySmsLog.emergency_id == emergency.id)
                    .order_by(EmergencySmsLog.sent_at.desc())
                    .limit(1)
                )
                prev_log = prev_res.scalar_one_or_none()
                if prev_log and prev_log.sms_status in ("SMS_SENT", "SMS_DELIVERED", "SMS_SIMULATED"):
                    logger.info(
                        f"[SMS] Emergency alert already dispatched for {emergency.id} "
                        f"(status={prev_log.sms_status}, SID={prev_log.sms_message_sid}). Returning existing log."
                    )
                    return prev_log

                # 2. Fetch Driver Name
                driver_name = getattr(settings, "DRIVER_NAME", "").strip()
                if not driver_name:
                    owner_id = emergency.owner_id
                    if not owner_id and emergency.vehicle_id:
                        v_res = await db.execute(select(Vehicle).where(Vehicle.id == emergency.vehicle_id))
                        v_obj = v_res.scalar_one_or_none()
                        if v_obj:
                            owner_id = v_obj.owner_id
                    if owner_id:
                        from app.models.owner import Owner
                        own_res = await db.execute(select(Owner).where(Owner.id == owner_id))
                        own_obj = own_res.scalar_one_or_none()
                        if own_obj and own_obj.name:
                            driver_name = own_obj.name
                if not driver_name:
                    driver_name = "Registered Driver"

                # 3. Fetch Vehicle Registration
                veh_plate = "Not Registered"
                if emergency.vehicle_id:
                    veh_res = await db.execute(
                        select(Vehicle).where(Vehicle.id == emergency.vehicle_id)
                    )
                    vehicle = veh_res.scalar_one_or_none()
                    if vehicle and vehicle.plate_number:
                        veh_plate = vehicle.plate_number

                # 4. Fetch HighwayAssistance record
                assist_name = "Nearest Toll Plaza Post"
                assist_dist_str = "N/A"
                assist_res = await db.execute(
                    select(HighwayAssistance)
                    .where(HighwayAssistance.emergency_id == emergency.id)
                    .limit(1)
                )
                assist = assist_res.scalar_one_or_none()
                if assist:
                    if assist.assistance_name:
                        assist_name = assist.assistance_name
                    if assist.distance_km is not None:
                        assist_dist_str = f"{assist.distance_km:.1f} km"

                # 5. Resolve incident location
                loc_str = emergency.place_name or (
                    f"{emergency.latitude:.4f}, {emergency.longitude:.4f}"
                    if (emergency.latitude is not None and emergency.longitude is not None)
                    else "GPS Tracked Location"
                )

                # 6. Resolve recipient
                to_number, recipient_source = await self._resolve_recipient(emergency.id, db)

                # 7. Application URL (configurable through PUBLIC_APP_URL)
                raw_url = getattr(settings, "PUBLIC_APP_URL", "http://10.69.155.132:5174/").strip()
                app_url = raw_url if raw_url else "http://10.69.155.132:5174/"

                # Format SMS body strictly adhering to specifications:
                # SMARTDRIVE GUARDIAN — EMERGENCY ALERT
                # 
                # Emergency assistance is required for this driver.
                # 
                # Driver Details:
                # Driver Name: [actual driver name]
                # Vehicle Registration: [actual vehicle registration]
                # Incident Location: [actual incident location]
                # Nearest Toll Plaza: [actual selected toll plaza]
                # Distance: [actual calculated distance, if available]
                # 
                # ACTION REQUIRED: Please review this emergency and arrange appropriate assistance.
                # 
                # Open SmartDrive Guardian:
                # [http://10.69.155.132:5174/]
                sms_body = (
                    "SMARTDRIVE GUARDIAN \u2014 EMERGENCY ALERT\n\n"
                    "Emergency assistance is required for this driver.\n\n"
                    "Driver Details:\n"
                    f"Driver Name: {driver_name}\n"
                    f"Vehicle Registration: {veh_plate}\n"
                    f"Incident Location: {loc_str}\n"
                    f"Nearest Toll Plaza: {assist_name}\n"
                    f"Distance: {assist_dist_str}\n\n"
                    "ACTION REQUIRED: Please review this emergency and arrange appropriate assistance.\n\n"
                    "Open SmartDrive Guardian:\n"
                    f"{app_url}"
                )

                from_number = settings.TWILIO_PHONE_NUMBER
                account_sid = settings.TWILIO_ACCOUNT_SID
                auth_token = settings.TWILIO_AUTH_TOKEN

                sms_log = EmergencySmsLog(
                    emergency_id=emergency.id,
                    to_phone_number=to_number or "UNCONFIGURED",
                    from_phone_number=from_number or None,
                    sms_body=sms_body,
                    sent_at=datetime.now(timezone.utc),
                )

                # ----------------------------------------------------------
                # Gate 1: Master switch disabled
                # ----------------------------------------------------------
                if not settings.EMERGENCY_SMS_ENABLED:
                    msg = (
                        "EMERGENCY_SMS_ENABLED=false. "
                        "SMS simulated — not dispatched to carrier. "
                        "Set EMERGENCY_SMS_ENABLED=true to enable real delivery."
                    )
                    logger.info(f"[SMS] {msg}")
                    sms_log.sms_status = "SMS_SIMULATED"
                    sms_log.sms_message_sid = f"SM_SIM_OFF_{uuid.uuid4().hex[:16]}"
                    sms_log.error_message = msg
                    db.add(sms_log)
                    await db.commit()
                    await manager.broadcast_to_all({
                        "type": "SMS_STATUS_UPDATE",
                        "emergency_id": emergency.id,
                        "sms_status": "SMS_SIMULATED",
                        "message_sid": sms_log.sms_message_sid,
                        "simulated": True,
                        "message": msg,
                        "to_number": to_number,
                        "recipient_source": recipient_source,
                    })
                    _log_benchmark(sms_log)
                    return sms_log

                # ----------------------------------------------------------
                # Gate 2: Recipient not configured
                # ----------------------------------------------------------
                if not to_number:
                    err_msg = (
                        f"No recipient phone number configured "
                        f"(source: {recipient_source}). SMS not dispatched. "
                        "Register a phone number on the toll contact or set TOLL_ASSISTANCE_PHONE_NUMBER."
                    )
                    logger.warning(f"[SMS] {err_msg}")
                    sms_log.sms_status = "SMS_FAILED"
                    sms_log.error_message = err_msg
                    db.add(sms_log)
                    await db.commit()
                    await manager.broadcast_to_all({
                        "type": "SMS_STATUS_UPDATE",
                        "emergency_id": emergency.id,
                        "sms_status": "SMS_FAILED",
                        "error": err_msg,
                    })
                    return sms_log

                # ----------------------------------------------------------
                # Gate 3: Provider credentials validation
                # ----------------------------------------------------------
                provider = (settings.SMS_PROVIDER or "twilio").lower()
                if provider == "msg91":
                    from_number = settings.MSG91_SENDER_ID or "MSG91"
                    if not (settings.MSG91_AUTH_KEY and settings.MSG91_TEMPLATE_ID):
                        err_msg = (
                            "MSG91 credentials missing. Set MSG91_AUTH_KEY and MSG91_TEMPLATE_ID "
                            "in backend/.env to enable MSG91 delivery."
                        )
                        logger.warning(f"[SMS] {err_msg}")
                        sms_log.sms_status = "SMS_FAILED"
                        sms_log.error_message = err_msg
                        db.add(sms_log)
                        await db.commit()
                        await manager.broadcast_to_all({
                            "type": "SMS_STATUS_UPDATE",
                            "emergency_id": emergency.id,
                            "sms_status": "SMS_FAILED",
                            "error": err_msg,
                            "provider": "msg91",
                        })
                        return sms_log
                else:
                    # Twilio provider validation
                    from_number = settings.TWILIO_PHONE_NUMBER
                    account_sid = settings.TWILIO_ACCOUNT_SID
                    auth_token = settings.TWILIO_AUTH_TOKEN
                    if not (account_sid and auth_token and from_number):
                        err_msg = (
                            "Twilio credentials (TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN / "
                            "TWILIO_PHONE_NUMBER) not fully configured in environment."
                        )
                        logger.warning(f"[SMS] {err_msg}")
                        sms_log.sms_status = "SMS_FAILED"
                        sms_log.error_message = err_msg
                        db.add(sms_log)
                        await db.commit()
                        await manager.broadcast_to_all({
                            "type": "SMS_STATUS_UPDATE",
                            "emergency_id": emergency.id,
                            "sms_status": "SMS_FAILED",
                            "error": err_msg,
                            "provider": "twilio",
                        })
                        return sms_log

                # ----------------------------------------------------------
                # Gate 4: Test mode — simulate, generate SID and do NOT call carrier
                # ----------------------------------------------------------
                if settings.EMERGENCY_SMS_TEST_MODE:
                    simulated_sid = f"SM_SIM_{uuid.uuid4().hex[:24]}"
                    msg = (
                        f"[TEST MODE] SMS simulated to {to_number} ({recipient_source}). "
                        f"SID={simulated_sid}. Carrier dispatch bypassed."
                    )
                    logger.info(f"[SMS] {msg}\nSMS Body:\n{sms_body}")
                    sms_log.sms_status = "SMS_SIMULATED"
                    sms_log.sms_message_sid = simulated_sid
                    sms_log.error_message = msg
                    db.add(sms_log)
                    await db.commit()
                    await manager.broadcast_to_all({
                        "type": "SMS_STATUS_UPDATE",
                        "emergency_id": emergency.id,
                        "sms_status": "SMS_SIMULATED",
                        "simulated": True,
                        "message_sid": simulated_sid,
                        "to_number": to_number,
                        "recipient_source": recipient_source,
                        "message": msg,
                        "provider": provider,
                    })
                    _log_benchmark(sms_log)
                    return sms_log

                # ----------------------------------------------------------
                # REAL DISPATCH (MSG91 or Twilio)
                # ----------------------------------------------------------
                if provider == "msg91":
                    try:
                        import httpx

                        # Clean mobile number for MSG91: digits only with country code e.g. 918618904572
                        clean_mobile = to_number.replace("+", "").strip()
                        msg91_payload = {
                            "template_id": settings.MSG91_TEMPLATE_ID,
                            "short_url": "0",
                            "recipients": [
                                {
                                    "mobiles": clean_mobile,
                                    "driver_name": driver_name,
                                    "vehicle_registration": veh_plate,
                                    "incident_location": loc_str,
                                    "nearest_toll": assist_name,
                                    "distance": assist_dist_str,
                                    "app_url": app_url,
                                }
                            ],
                        }
                        if settings.MSG91_SENDER_ID:
                            msg91_payload["sender"] = settings.MSG91_SENDER_ID

                        headers = {
                            "authkey": settings.MSG91_AUTH_KEY,
                            "content-type": "application/json",
                            "accept": "application/json",
                        }

                        async with httpx.AsyncClient(timeout=30.0) as http_client:
                            resp = await http_client.post(
                                "https://control.msg91.com/api/v5/flow",
                                json=msg91_payload,
                                headers=headers,
                            )
                            resp_json = {}
                            try:
                                resp_json = resp.json()
                            except Exception:
                                pass

                            if resp.status_code == 200 and resp_json.get("type") != "error":
                                req_id = str(
                                    resp_json.get("message")
                                    or resp_json.get("request_id")
                                    or f"MSG91_{uuid.uuid4().hex[:12]}"
                                )
                                sms_log.sms_message_sid = req_id
                                sms_log.sms_status = "SMS_SENT"
                                db.add(sms_log)
                                await db.commit()

                                logger.info(
                                    f"[SMS] MSG91 emergency alert dispatched: RequestID={req_id} "
                                    f"to={to_number} ({recipient_source}) emergency={emergency.id}"
                                )
                                await manager.broadcast_to_all({
                                    "type": "SMS_STATUS_UPDATE",
                                    "emergency_id": emergency.id,
                                    "sms_status": "SMS_SENT",
                                    "message_sid": req_id,
                                    "to_number": to_number,
                                    "recipient_source": recipient_source,
                                    "provider": "msg91",
                                })
                                return sms_log
                            else:
                                err_detail = (
                                    resp_json.get("message")
                                    or resp.text
                                    or f"HTTP {resp.status_code}"
                                )
                                err_msg = f"MSG91 dispatch rejected ({resp.status_code}): {err_detail}"
                                logger.error(f"[SMS] {err_msg}")
                                sms_log.sms_status = "SMS_FAILED"
                                sms_log.error_message = err_msg
                                db.add(sms_log)
                                await db.commit()
                                await manager.broadcast_to_all({
                                    "type": "SMS_STATUS_UPDATE",
                                    "emergency_id": emergency.id,
                                    "sms_status": "SMS_FAILED",
                                    "error": err_msg,
                                    "to_number": to_number,
                                    "provider": "msg91",
                                })
                                return sms_log

                    except Exception as msg91_err:
                        err = f"MSG91 connection error: {msg91_err}"
                        logger.error(f"[SMS] {err}", exc_info=True)
                        sms_log.sms_status = "SMS_FAILED"
                        sms_log.error_message = err
                        db.add(sms_log)
                        await db.commit()
                        await manager.broadcast_to_all({
                            "type": "SMS_STATUS_UPDATE",
                            "emergency_id": emergency.id,
                            "sms_status": "SMS_FAILED",
                            "error": err,
                            "to_number": to_number,
                            "provider": "msg91",
                        })
                        return sms_log

                # Otherwise: Twilio dispatch
                try:
                    from twilio.rest import Client

                    client = Client(account_sid, auth_token)
                    status_cb = settings.TWILIO_STATUS_CALLBACK_URL or None

                    # If trial template is configured, use the pre-approved trial template name
                    trial_template_name = "sms_event_notifications"
                    body_to_send = trial_template_name if settings.TWILIO_USE_TRIAL_TEMPLATE else sms_body

                    try:
                        # Run synchronous Twilio call in worker thread (non-blocking)
                        message = await asyncio.wait_for(
                            asyncio.to_thread(
                                client.messages.create,
                                to=to_number,
                                from_=from_number,
                                body=body_to_send,
                                status_callback=status_cb,
                            ),
                            timeout=30.0,
                        )
                    except Exception as initial_err:
                        err_code = getattr(initial_err, "code", None)
                        # Twilio error 572006: Trial accounts can only use predefined SMS templates
                        if err_code == 572006 and body_to_send != trial_template_name:
                            logger.warning(
                                f"[SMS] Twilio returned 572006 for custom body. "
                                f"Retrying with pre-approved trial template '{trial_template_name}'..."
                            )
                            message = await asyncio.wait_for(
                                asyncio.to_thread(
                                    client.messages.create,
                                    to=to_number,
                                    from_=from_number,
                                    body=trial_template_name,
                                    status_callback=status_cb,
                                ),
                                timeout=30.0,
                            )
                        else:
                            raise initial_err

                    sms_log.sms_message_sid = message.sid
                    sms_log.sms_status = "SMS_SENT"
                    db.add(sms_log)
                    await db.commit()

                    logger.info(
                        f"[SMS] Twilio emergency alert dispatched: SID={message.sid} "
                        f"to={to_number} ({recipient_source}) emergency={emergency.id}"
                    )
                    await manager.broadcast_to_all({
                        "type": "SMS_STATUS_UPDATE",
                        "emergency_id": emergency.id,
                        "sms_status": "SMS_SENT",
                        "message_sid": message.sid,
                        "to_number": to_number,
                        "recipient_source": recipient_source,
                        "provider": "twilio",
                    })
                    _log_benchmark(sms_log)
                    return sms_log

                except asyncio.TimeoutError:
                    err = "Twilio API call timed out after 30 seconds."
                    logger.error(f"[SMS] {err}")
                    sms_log.sms_status = "SMS_FAILED"
                    sms_log.error_message = err
                    db.add(sms_log)
                    await db.commit()
                    await manager.broadcast_to_all({
                        "type": "SMS_STATUS_UPDATE",
                        "emergency_id": emergency.id,
                        "sms_status": "SMS_FAILED",
                        "error": err,
                        "to_number": to_number,
                        "provider": "twilio",
                    })
                    _log_benchmark(sms_log)
                    return sms_log

                except Exception as send_err:
                    err_code = getattr(send_err, "code", None)
                    err_str = str(send_err)
                    logger.error(
                        f"[SMS] Twilio message create error (code={err_code}): {send_err}",
                        exc_info=True,
                    )
                    # Friendly explanatory error message
                    if err_code == 572006:
                        friendly_err = (
                            "Twilio Error 572006: Trial accounts can only use predefined SMS templates. "
                            "Pre-approved template 'sms_event_notifications' or account upgrade required."
                        )
                    elif err_code == 21608:
                        friendly_err = f"Twilio Error 21608: The recipient {to_number} is unverified. Add it under Twilio Console > Verified Caller IDs."
                    elif err_code == 21211:
                        friendly_err = f"Twilio Error 21211: Invalid recipient phone format ({to_number}). Must be valid E.164."
                    else:
                        friendly_err = f"Twilio Error {err_code or ''}: {err_str}".strip()

                    sms_log.sms_status = "SMS_FAILED"
                    sms_log.error_message = friendly_err
                    db.add(sms_log)
                    await db.commit()
                    await manager.broadcast_to_all({
                        "type": "SMS_STATUS_UPDATE",
                        "emergency_id": emergency.id,
                        "sms_status": "SMS_FAILED",
                        "error": friendly_err,
                        "to_number": to_number,
                        "provider": "twilio",
                    })
                    _log_benchmark(sms_log)
                    return sms_log

        except Exception as exc:
            logger.error(
                f"[SMS] Error in send_emergency_alert for {emergency_id}: {exc}",
                exc_info=True,
            )
            return None

    # ------------------------------------------------------------------
    # Inbound SMS webhook handler
    # ------------------------------------------------------------------

    async def handle_incoming_sms(
        self,
        from_number: str,
        body: str,
        message_sid: Optional[str] = None,
        db: Optional[AsyncSession] = None,
    ) -> Tuple[bool, str, Optional[str]]:
        """Process inbound SMS reply from toll assistance.

        Returns (success: bool, reply_twiml_text: str, emergency_id: Optional[str]).
        """
        # Accept from either configured toll number, test recipient, or override number
        raw_toll = getattr(settings, "TOLL_ASSISTANCE_PHONE_NUMBER", "")
        configured_toll = raw_toll if isinstance(raw_toll, str) else ""

        raw_override = getattr(settings, "EMERGENCY_SMS_RECIPIENT_OVERRIDE", "")
        override = raw_override if isinstance(raw_override, str) else ""

        raw_test = getattr(settings, "SMS_TEST_RECIPIENT", "")
        test_recip = raw_test if isinstance(raw_test, str) else ""

        sender_authorized = (
            (bool(configured_toll) and _phone_numbers_match(from_number, configured_toll))
            or (bool(override) and _phone_numbers_match(from_number, override))
            or (bool(test_recip) and _phone_numbers_match(from_number, test_recip))
        )

        if not sender_authorized:
            logger.warning(
                f"[SMS] Unauthorized sender {from_number} does not match "
                f"configured TOLL_ASSISTANCE_PHONE_NUMBER ({configured_toll}), "
                f"SMS_TEST_RECIPIENT ({test_recip}), or EMERGENCY_SMS_RECIPIENT_OVERRIDE ({override})"
            )
            return (
                False,
                "SmartDrive Guardian: Unauthorized sender phone number.",
                None,
            )

        # Parse command: ACCEPT or REJECT (and optional Emergency ID)
        cleaned_body = body.strip()
        match = re.match(
            r"^(ACCEPT|REJECT)(?:\s+([A-Za-z0-9\-#]+))?$", cleaned_body, re.IGNORECASE
        )
        if not match:
            return (
                False,
                "SmartDrive Guardian: Invalid format. Reply with: ACCEPT <Emergency ID> or REJECT <Emergency ID>.",
                None,
            )

        action = match.group(1).upper()
        target_token = match.group(2)
        if target_token:
            target_token = target_token.strip().replace("#", "").replace("-", "")

        # Find matching emergency
        target_emergency: Optional[EmergencyEvent] = None

        if target_token:
            # Match by full ID or last 8 characters
            q = select(EmergencyEvent).where(
                (EmergencyEvent.id == target_token)
                | (EmergencyEvent.id.ilike(f"%{target_token}"))
            )
            res = await db.execute(q)
            target_emergency = res.scalar_one_or_none()

            if not target_emergency:
                res_all = await db.execute(
                    select(EmergencyEvent)
                    .order_by(EmergencyEvent.detected_at.desc())
                    .limit(25)
                )
                for ev in res_all.scalars():
                    ev_stripped = ev.id.replace("-", "").upper()
                    if ev_stripped.endswith(target_token.upper()) or ev.id == target_token:
                        target_emergency = ev
                        break

            if not target_emergency:
                return (
                    False,
                    f"SmartDrive Guardian: Emergency #{target_token} not found.",
                    None,
                )
        else:
            # If no ID specified, look for active emergencies (single active emergency)
            q = (
                select(EmergencyEvent)
                .where(EmergencyEvent.status.in_(["ACTIVE", "DRIVER_RECOVERED"]))
                .order_by(EmergencyEvent.detected_at.desc())
            )
            res = await db.execute(q)
            active_events = list(res.scalars().all())

            if not active_events:
                return (
                    False,
                    "SmartDrive Guardian: No active emergencies found to respond to.",
                    None,
                )
            if len(active_events) > 1:
                return (
                    False,
                    "SmartDrive Guardian: Multiple active emergencies. Please specify ID: ACCEPT <Emergency ID>",
                    None,
                )
            target_emergency = active_events[0]

        short_id = target_emergency.id.replace("-", "")[-8:].upper()

        # Verify emergency is still eligible for response
        if target_emergency.status not in ("ACTIVE", "DRIVER_RECOVERED"):
            return (
                False,
                f"SmartDrive Guardian: Emergency #{short_id} is already in status '{target_emergency.status}'.",
                target_emergency.id,
            )

        now = datetime.now(timezone.utc)
        response_status_standard = "ACCEPTED" if action.startswith("ACCEPT") else "REJECTED"

        if response_status_standard == "ACCEPTED":
            explanation_msg = "Highway assistance has accepted the emergency request."
            reply_text = f"SmartDrive Guardian: Emergency #{short_id} has been ACCEPTED. Dispatch details recorded."
        else:
            explanation_msg = "Highway assistance rejected the request."
            reply_text = f"SmartDrive Guardian: Emergency #{short_id} has been marked REJECTED."

        # Update EmergencyEvent directly
        target_emergency.status = "ASSISTANCE_RESPONDED"
        target_emergency.assistance_response_status = response_status_standard
        target_emergency.response_source = "SMS"
        target_emergency.response_message = cleaned_body
        target_emergency.responded_at = now

        # Update HighwayAssistance table record if exists
        try:
            assist_res = await db.execute(
                select(HighwayAssistance)
                .where(HighwayAssistance.emergency_id == target_emergency.id)
                .limit(1)
            )
            assist = assist_res.scalar_one_or_none()
            if assist:
                assist.status = response_status_standard
                assist.resolved_at = now
        except Exception as e:
            logger.error(f"[SMS] Could not update HighwayAssistance for {target_emergency.id}: {e}")

        # Notify in-memory risk engine
        try:
            from app.risk_engine.emergency_engine import emergency_engine
            emergency_engine.on_emergency_responded(target_emergency.id)
        except Exception as eng_err:
            logger.debug(f"[SMS] Emergency engine sync: {eng_err}")

        # Update or create EmergencySmsLog
        log_res = await db.execute(
            select(EmergencySmsLog)
            .where(EmergencySmsLog.emergency_id == target_emergency.id)
            .order_by(EmergencySmsLog.sent_at.desc())
            .limit(1)
        )
        sms_log = log_res.scalar_one_or_none()
        if not sms_log:
            sms_log = EmergencySmsLog(
                emergency_id=target_emergency.id,
                to_phone_number=from_number,
                sent_at=now,
            )
            db.add(sms_log)

        sms_log.assistance_phone_number = from_number
        sms_log.assistance_response_status = response_status_standard
        sms_log.assistance_response_message = cleaned_body
        sms_log.assistance_responded_at = now

        await db.commit()

        # Broadcast ASSISTANCE_RESPONSE via existing WebSocket manager
        try:
            await manager.broadcast_to_all({
                "type": "ASSISTANCE_RESPONSE",
                "emergency_id": target_emergency.id,
                "status": "ASSISTANCE_RESPONDED",
                "response_status": response_status_standard,
                "response_source": "SMS",
                "message": explanation_msg,
                "response_message": cleaned_body,
                "raw_response": cleaned_body,
                "responded_at": now.isoformat(),
                "phone_number": from_number,
            })
            logger.info(
                f"[SMS] ASSISTANCE_RESPONSE broadcast: emergency={target_emergency.id} "
                f"action={response_status_standard} sender={from_number}"
            )
        except Exception as ws_err:
            logger.error(f"[SMS] WebSocket broadcast error: {ws_err}")

        return True, reply_text, target_emergency.id

    # ------------------------------------------------------------------
    # Delivery status webhook handler
    # ------------------------------------------------------------------

    async def handle_delivery_status(
        self,
        message_sid: str,
        message_status: str,
        db: AsyncSession,
        error_code: Optional[str] = None,
        error_message: Optional[str] = None,
    ):
        """Update delivery status callback from Twilio."""
        try:
            res = await db.execute(
                select(EmergencySmsLog).where(EmergencySmsLog.sms_message_sid == message_sid)
            )
            sms_log = res.scalar_one_or_none()
            if not sms_log:
                logger.warning(f"[SMS] Delivery callback for unknown message SID {message_sid}")
                return

            status_map = {
                "delivered": "SMS_DELIVERED",
                "undelivered": "SMS_FAILED",
                "failed": "SMS_FAILED",
                "sent": "SMS_SENT",
                "queued": "SMS_PENDING",
            }
            new_status = status_map.get(message_status.lower(), f"SMS_{message_status.upper()}")
            sms_log.sms_status = new_status
            sms_log.delivery_updated_at = datetime.now(timezone.utc)
            if error_code or error_message:
                sms_log.error_message = f"Twilio Delivery Error {error_code or ''}: {error_message or ''}".strip()
            await db.commit()

            logger.info(f"[SMS] Updated delivery status for SID={message_sid}: {new_status}")

            await manager.broadcast_to_all({
                "type": "SMS_STATUS_UPDATE",
                "emergency_id": sms_log.emergency_id,
                "sms_status": new_status,
                "message_sid": message_sid,
                "error": sms_log.error_message,
            })
        except Exception as exc:
            logger.error(f"[SMS] Error in handle_delivery_status: {exc}", exc_info=True)


sms_service = SmsService()

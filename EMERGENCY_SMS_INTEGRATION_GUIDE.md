# Driver Alertness Monitoring System (DAMS)
## Emergency SMS Alert & Highway Toll Assistance Integration Guide

> **Prototype Disclaimer:**
> This implementation is an academic and laboratory prototype. Real-world emergency dispatch to highway toll plazas or emergency services requires operational agreements, verified authorization, dedicated short-codes or registered sender IDs with national authorities (e.g., NHAI, MoRTH), and compliance with local telecommunications regulations.

---

## 1. Overview of the Integration

The **Emergency SMS Alert Integration** extends the Driver Alertness Monitoring System (DAMS) with automated, real-time emergency dispatching via SMS directly to the SMS inbox of the relevant highway toll plaza control room or emergency response operator.

### Key Capabilities:
- **Zero App/Website Requirement for Operator:** Toll operators receive a standard text message in their normal mobile inbox and can reply `ACCEPT` or `REJECT` via SMS.
- **Safety Gates & Simulation Mode:** Accidental real SMS charges or spam are prevented by a dual-switch safeguard:
  - `EMERGENCY_SMS_ENABLED=false` (master disable switch)
  - `EMERGENCY_SMS_TEST_MODE=true` (simulates SMS delivery, logs payload, broadcasts WebSocket updates, no Twilio API calls)
- **Database-Backed Highway Toll Plaza Contacts:** Full persistent management of highway checkpoints, including GPS coordinates, highway codes (NH-48, NICE Road, NH-75), KM markers, and active/default flags.
- **GPS-Based Nearest Contact Selection:** When an emergency triggers, the system computes the vehicle's geodesic distance to all registered active toll plazas using the **Haversine formula** and dispatches the alert to the closest post. If GPS is unavailable, it gracefully falls back to the default registered contact.
- **Full Bidirectional Webhook Support:** Inbound replies (`ACCEPT` / `REJECT`) from the registered toll phone or override number update the emergency status in real-time, syncing immediately to the live Owner Dashboard via WebSockets.
- **Interactive UI in Owner Dashboard:** Dashboard users can seed 5 standard demo checkpoints, add custom toll plazas, toggle active states, preview test SMS messages, and monitor SMS delivery badges (`SMS_SIMULATED`, `SMS_DELIVERED`, `SMS_FAILED`).

---

## 2. Complete End-to-End Flow

```mermaid
sequenceDiagram
    autonumber
    participant AI as AI Vision Service (Laptop 1)
    participant RE as Risk Engine (Laptop 2)
    participant EE as Emergency Engine
    participant DB as SQLite / PostgreSQL
    participant SMS as SMS Service (Twilio)
    participant Operator as Toll Plaza Operator Handset
    participant Dash as Owner Dashboard (Web)

    AI->>RE: Drowsiness telemetry (EAR, MAR, PERCLOS, Head Pose)
    Note over RE: Track microsleep events & cumulative fatigue
    RE->>EE: Microsleep detected (Event >= 2 AND Drowsiness > 50%)
    Note over EE: Validate cooldown & existing active emergencies
    EE->>DB: Create EmergencyEvent (Status: ACTIVE)
    EE->>Dash: Broadcast EMERGENCY_TRIGGERED via WebSocket
    EE-)SMS: asyncio.create_task(send_emergency_alert(emergency_id))
    
    alt EMERGENCY_SMS_ENABLED == false
        Note over SMS: Master switch off -> Mark SMS_DISABLED, abort.
    else EMERGENCY_SMS_TEST_MODE == true
        SMS->>DB: Query nearest active TollContact by GPS
        Note over SMS: Log simulated SMS body, audit record in DB
        SMS->>DB: Update sms_status = 'SMS_SIMULATED'
        SMS->>Dash: Broadcast SMS_STATUS_UPDATE (SIMULATED)
    else Live SMS Delivery
        SMS->>DB: Query nearest active TollContact by GPS
        SMS->>SMS: Validate E.164 phone format
        SMS->>Operator: Twilio API dispatch text message
        SMS->>DB: Update sms_status = 'SMS_DELIVERED'
        SMS->>Dash: Broadcast SMS_STATUS_UPDATE (DELIVERED)
        Operator->>SMS: Inbound reply: "ACCEPT" / "REJECT"
        SMS->>DB: Update EmergencyEvent (Status: ASSISTANCE_RESPONDED)
        SMS->>Dash: Broadcast ASSISTANCE_RESPONDED via WebSocket
    end
```

---

## 3. Files Created and Modified

### Newly Created Files:
1. `backend/app/models/toll_contact.py`
   - SQLAlchemy model `TollContact` for persistent highway checkpoint management.
   - Fields: `id`, `name`, `highway`, `location_description`, `km_marker`, `phone_number`, `latitude`, `longitude`, `is_active`, `is_default`, `is_test_contact`, `notes`, `created_at`, `updated_at`.
2. `backend/app/api/v1/toll_contact_routes.py`
   - Complete REST API for toll contacts:
     - `GET /api/v1/toll-contacts/` — List all contacts (with `?active_only=true` filter)
     - `POST /api/v1/toll-contacts/` — Create new contact with E.164 phone validation
     - `GET /api/v1/toll-contacts/{id}` — Get single contact
     - `PUT /api/v1/toll-contacts/{id}` — Update contact details
     - `DELETE /api/v1/toll-contacts/{id}` — Remove contact
     - `POST /api/v1/toll-contacts/seed-demo` — Seed 5 standard Karnataka/NHAI demo checkpoints with test flags
     - `GET /api/v1/toll-contacts/nearest` — Haversine-based GPS nearest contact lookup
     - `POST /api/v1/toll-contacts/{id}/test-sms` — Safe test SMS endpoint with simulation payload
3. `backend/tests/test_sms_emergency.py`
   - 14 automated pytest tests covering all emergency SMS requirements and safety constraints (all Twilio calls mocked).

### Modified Files:
4. `backend/app/models/__init__.py`
   - Registered `TollContact` and added to `__all__`.
5. `backend/app/core/config.py`
   - Added configuration settings: `EMERGENCY_SMS_ENABLED`, `EMERGENCY_SMS_TEST_MODE`, `EMERGENCY_SMS_RECIPIENT_OVERRIDE`, `SMS_PROVIDER`.
6. `backend/app/db/database.py`
   - Auto-migrated `emergency_sms_logs` table schema for SQLite dev databases; `toll_contacts` created on startup.
7. `backend/app/api/v1/router.py`
   - Registered `toll_contact_routes` router at `/api/v1/toll-contacts`.
8. `backend/app/services/sms_service.py`
   - Complete rewrite:
     - Multi-tiered safety gates (`EMERGENCY_SMS_ENABLED`, `EMERGENCY_SMS_TEST_MODE`)
     - DB-backed nearest contact lookup with default fallback
     - Recipient override support (`EMERGENCY_SMS_RECIPIENT_OVERRIDE`)
     - E.164 phone validation (`_validate_e164_phone`)
     - 30-second timeout with `asyncio.wait_for`
     - Status updates saved to DB and pushed via WebSocket
9. `backend/app/main.py`
   - Added `seed_default_toll_contacts()` to application lifespan to automatically populate demo toll contacts if table is empty.
10. `frontend/owner-dashboard/src/App.tsx`
    - Added `TollContactItem` interface and state management.
    - Updated `EmergencyAlertCard` to support `SMS_SIMULATED` badge.
    - Updated emergency history table to display `SIMULATED (TEST)` status.
    - Built **Highway Toll Plaza Contacts & SMS Gateway** UI with seed, add, delete, toggle active, and test SMS simulation modal.
11. `frontend/owner-dashboard/src/App.css`
    - Added comprehensive styling for toll cards, badges, test SMS preview modal, and forms.
12. `backend/.env` & `backend/.env.example`
    - Documented all new configuration variables with clear descriptions and safety defaults.
13. `backend/tests/test_emergency_engine.py` & `backend/tests/test_phase4_risk_engine.py`
    - Updated test suites so all tests pass cleanly under `pytest tests/ -v`.

---

## 4. Installation & Environment Setup

### 4.1. Install Backend Dependencies
Ensure Python 3.11+ is installed. In the `backend/` directory, install required packages:
```bash
cd backend
pip install -r requirements.txt
pip install pytest pytest-asyncio
```

### 4.2. Configure `.env`
Edit `backend/.env` to configure your SMS settings:

```ini
# ==============================================================================
# TWILIO SMS GATEWAY SETTINGS
# ==============================================================================
SMS_PROVIDER=twilio
TWILIO_ACCOUNT_SID=your_actual_account_sid_here
TWILIO_AUTH_TOKEN=your_actual_auth_token_here
TWILIO_PHONE_NUMBER=+1234567890

# Fallback toll phone number (used if no DB contact is found)
TOLL_ASSISTANCE_PHONE_NUMBER=+918618904572

# ==============================================================================
# SAFETY SWITCHES FOR EMERGENCY SMS
# ==============================================================================
# Master switch: Set to 'true' to allow any SMS processing
EMERGENCY_SMS_ENABLED=false

# Test Mode switch:
# - true: SIMULATION ONLY. Generates message, logs to console, updates DB to SMS_SIMULATED,
#         broadcasts to dashboard via WebSocket. NO real SMS is dispatched, NO Twilio costs.
# - false: LIVE DELIVERY. Sends real SMS via Twilio to verified phone numbers.
EMERGENCY_SMS_TEST_MODE=true

# Recipient override:
# When set, ALL emergency SMS messages will be routed to this number regardless of
# toll plaza selection. Essential for testing before live deployment.
EMERGENCY_SMS_RECIPIENT_OVERRIDE=
```

---

## 5. How to Run the System

### Step 1: Start the Backend (FastAPI)
```powershell
cd "d:\MAJOR PROJECT\DDES\Driver-Alertness-Monitering-System\backend"
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
*Toll contacts and dev vehicles will automatically seed if running against a fresh database.*

### Step 2: Start the AI Service (Laptop 1 or separate terminal)
```powershell
cd "d:\MAJOR PROJECT\DDES\Driver-Alertness-Monitering-System\ai-service"
python src/main.py
```

### Step 3: Start the Owner Dashboard (Frontend)
```powershell
cd "d:\MAJOR PROJECT\DDES\Driver-Alertness-Monitering-System\frontend\owner-dashboard"
npm run dev
```
Open [http://localhost:5173](http://localhost:5173) in your browser.

---

## 6. How to Test Without Sending Real SMS (Simulation Mode)

By default, the system runs safely in simulation mode:
1. Ensure `.env` has:
   ```ini
   EMERGENCY_SMS_ENABLED=true
   EMERGENCY_SMS_TEST_MODE=true
   ```
2. In the Owner Dashboard, navigate to the **Emergency** tab.
3. Scroll to the **HIGHWAY TOLL PLAZA CONTACTS & SMS GATEWAY** section.
4. Click **"🌱 Seed Demo Contacts"** (if not already seeded).
5. On any toll contact card, click **"🧪 Test Simulated SMS"**.
6. A simulated dispatch window will appear showing:
   - Recipient Name and Phone Number
   - Delivery Status: `SMS_SIMULATED`
   - Exact formatted SMS message text
7. Trigger an emergency manually by clicking **"🚨 REQUEST HIGHWAY ASSISTANCE (MANUAL DEMO)"**.
8. Notice the emergency alert card displays:
   `🧪 SMS SIMULATED (TEST MODE)`
   Audit logs are saved in the database under `emergency_sms_logs`.

---

## 7. How to Send a Real Test SMS (Live Verification)

> **Pre-requisites:**
> - Active Twilio Account with SMS balance
> - Verified Sender Number / Twilio Number
> - Destination phone number verified in your Twilio Console (if on a trial account)

1. Set the following in `backend/.env`:
   ```ini
   EMERGENCY_SMS_ENABLED=true
   EMERGENCY_SMS_TEST_MODE=false
   EMERGENCY_SMS_RECIPIENT_OVERRIDE=+91YOURPHONENUMBER
   ```
2. Restart the FastAPI backend.
3. Open the Dashboard **Emergency** tab and click **"🚨 REQUEST HIGHWAY ASSISTANCE (MANUAL DEMO)"**.
4. Check your handset. You will receive an SMS containing:
   ```
   [CRITICAL] DAMS DRIVER EMERGENCY ALERT
   Vehicle: KA-09-AB-1234
   Driver: SmartDrive Owner
   Location: NH-48, Nelamangala (13.0966, 77.3922)
   Fatigue: 2 microsleep events, 50.1% drowsiness.
   Nearest Toll: Nelamangala Toll Plaza
   Reply ACCEPT to confirm highway dispatch, or REJECT if unable to assist.
   ```
5. Reply `ACCEPT` directly from your mobile SMS inbox.
6. The dashboard will instantly update from `📱 SMS DELIVERED` to `✓ ASSISTANCE ACCEPTED (via SMS)`.

---

## 8. Automated Test Suite

Run the full automated test suite (all Twilio API interactions mocked; safe to run anytime):
```powershell
cd "d:\MAJOR PROJECT\DDES\Driver-Alertness-Monitering-System\backend"
python -m pytest tests/ -v
```
All **31 automated tests** will pass:
- 16 tests in `test_emergency_engine.py` (state transitions, microsleep counts, recovery windows)
- 14 tests in `test_sms_emergency.py` (E.164 validation, test mode gating, GPS Haversine selection, inbound webhook)
- 1 test in `test_gps_and_trip.py` (GPS tracking, trip persistence)

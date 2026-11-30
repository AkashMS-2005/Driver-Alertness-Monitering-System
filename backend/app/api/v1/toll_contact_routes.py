"""Toll Contact management routes — CRUD for registered toll plaza / highway emergency contacts.

Endpoints:
  GET    /api/v1/toll-contacts/             — list all contacts (admin)
  POST   /api/v1/toll-contacts/             — create a new contact (admin)
  GET    /api/v1/toll-contacts/{id}         — get a single contact
  PUT    /api/v1/toll-contacts/{id}         — update a contact
  DELETE /api/v1/toll-contacts/{id}         — delete a contact
  POST   /api/v1/toll-contacts/seed-demo    — seed demo contacts for development
  GET    /api/v1/toll-contacts/nearest      — find nearest active contact given GPS coords
  POST   /api/v1/toll-contacts/{id}/test-sms — send a test (simulated) SMS to this contact

Security note:
  In production, protect POST/PUT/DELETE with admin-only authentication.
  The GET routes are read-only and safe for dashboard use.

⚠️  PROTOTYPE DISCLAIMER:
  All contacts seeded here are TEST/DEMO contacts using labelled placeholder numbers.
  In production, register only verified phone numbers of consented emergency contacts.
  Real-world deployment requires operational agreements with relevant authorities.
"""

import math
import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, field_validator
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.db.database import get_db
from app.models.toll_contact import TollContact

logger = logging.getLogger("smartdrive")
router = APIRouter()


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class TollContactCreate(BaseModel):
    name: str
    highway: Optional[str] = None
    location_description: Optional[str] = None
    km_marker: Optional[float] = None
    phone_number: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    is_active: bool = True
    is_default: bool = False
    is_test_contact: bool = True  # Default True for safety — prevents accidental real SMS
    notes: Optional[str] = None

    @field_validator("phone_number")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        import re
        stripped = re.sub(r"[\s\-\(\)]", "", v)
        if not re.match(r"^\+?[0-9]{7,15}$", stripped):
            raise ValueError(
                f"Invalid phone number format: '{v}'. "
                "Use E.164 format (+91XXXXXXXXXX) or a local 10-digit number."
            )
        return stripped


class TollContactUpdate(BaseModel):
    name: Optional[str] = None
    highway: Optional[str] = None
    location_description: Optional[str] = None
    km_marker: Optional[float] = None
    phone_number: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    is_active: Optional[bool] = None
    is_default: Optional[bool] = None
    is_test_contact: Optional[bool] = None
    notes: Optional[str] = None

    @field_validator("phone_number")
    @classmethod
    def validate_phone(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        import re
        stripped = re.sub(r"[\s\-\(\)]", "", v)
        if not re.match(r"^\+?[0-9]{7,15}$", stripped):
            raise ValueError(
                f"Invalid phone number format: '{v}'. "
                "Use E.164 format (+91XXXXXXXXXX) or a local 10-digit number."
            )
        return stripped


class TollContactOut(BaseModel):
    id: str
    name: str
    highway: Optional[str]
    location_description: Optional[str]
    km_marker: Optional[float]
    phone_number: str
    latitude: Optional[float]
    longitude: Optional[float]
    is_active: bool
    is_default: bool
    is_test_contact: bool
    notes: Optional[str]
    created_at: datetime
    updated_at: Optional[datetime]
    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Demo seed data
# These are LABELLED TEST CONTACTS with placeholder phone numbers.
# Replace phone numbers with verified real numbers before production use.
# ---------------------------------------------------------------------------

DEMO_CONTACTS = [
    {
        "name": "Brahmarakotlu Toll Plaza (TEST)",
        "highway": "NH-73 Bantwal",
        "location_description": "NH-73, Brahmarakotlu, Bantwal, Karnataka",
        "km_marker": None,
        "phone_number": "+918618904572",
        "latitude": 12.8797,
        "longitude": 75.0216,
        "is_active": True,
        "is_default": False,
        "is_test_contact": True,
        "notes": "Coastal Karnataka NH-73 Bantwal/Mangaluru emergency contact.",
    },
    {
        "name": "Hejamadi Toll Plaza (TEST)",
        "highway": "NH-66 Udupi/Mangaluru",
        "location_description": "NH-66, Hejamadi, Karnataka",
        "km_marker": None,
        "phone_number": "+918618904572",
        "latitude": 13.0847,
        "longitude": 74.7876,
        "is_active": True,
        "is_default": False,
        "is_test_contact": True,
        "notes": "Coastal Karnataka NH-66 toll post.",
    },
    {
        "name": "Talapady Toll Plaza (TEST)",
        "highway": "NH-66 Mangaluru",
        "location_description": "NH-66, Talapady border, Karnataka",
        "km_marker": None,
        "phone_number": "+918618904572",
        "latitude": 12.7589,
        "longitude": 74.8778,
        "is_active": True,
        "is_default": False,
        "is_test_contact": True,
        "notes": "Karnataka/Kerala border NH-66 toll post.",
    },
    {
        "name": "Nelamangala Toll Plaza (TEST)",
        "highway": "NH-48",
        "location_description": "NH-48, km 27, Nelamangala, Karnataka 562123",
        "km_marker": 27.0,
        "phone_number": "+918618904572",
        "latitude": 13.0966,
        "longitude": 77.3922,
        "is_active": True,
        "is_default": True,
        "is_test_contact": True,
        "notes": "Demo/test contact for NH-48 corridor.",
    },
    {
        "name": "Tumkur Toll Plaza (TEST)",
        "highway": "NH-48",
        "location_description": "NH-48, km 65, near Tumkur, Karnataka",
        "km_marker": 65.0,
        "phone_number": "+918618904572",
        "latitude": 13.3409,
        "longitude": 77.1019,
        "is_active": True,
        "is_default": False,
        "is_test_contact": True,
        "notes": "Demo/test contact near Tumkur.",
    },
    {
        "name": "Kengeri Toll Plaza (TEST)",
        "highway": "NICE Road",
        "location_description": "NICE Road, Kengeri, Bengaluru, Karnataka",
        "km_marker": None,
        "phone_number": "+918618904572",
        "latitude": 12.9037,
        "longitude": 77.4863,
        "is_active": True,
        "is_default": False,
        "is_test_contact": True,
        "notes": "NICE Road Kengeri post.",
    },
    {
        "name": "Hoskote Toll Plaza (TEST)",
        "highway": "NH-75",
        "location_description": "NH-75, Hoskote, Karnataka",
        "km_marker": None,
        "phone_number": "+918618904572",
        "latitude": 13.0679,
        "longitude": 77.7983,
        "is_active": True,
        "is_default": False,
        "is_test_contact": True,
        "notes": "NH-75 Hoskote post.",
    },
    {
        "name": "Mandya Toll Plaza (TEST)",
        "highway": "NH-275",
        "location_description": "NH-275, Mandya, Karnataka",
        "km_marker": None,
        "phone_number": "+918618904572",
        "latitude": 12.5218,
        "longitude": 76.8951,
        "is_active": True,
        "is_default": False,
        "is_test_contact": True,
        "notes": "Bengaluru-Mysuru expressway toll post.",
    },
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


# ---------------------------------------------------------------------------
# CRUD endpoints
# ---------------------------------------------------------------------------

@router.get("/", response_model=list[TollContactOut])
async def list_toll_contacts(
    active_only: bool = False,
    db: AsyncSession = Depends(get_db),
):
    """List all registered toll contacts.

    Pass ?active_only=true to get only contacts with is_active=True.
    """
    q = select(TollContact)
    if active_only:
        q = q.where(TollContact.is_active == True)
    q = q.order_by(TollContact.is_default.desc(), TollContact.name)
    result = await db.execute(q)
    return result.scalars().all()


@router.post("/", response_model=TollContactOut, status_code=status.HTTP_201_CREATED)
async def create_toll_contact(
    payload: TollContactCreate,
    db: AsyncSession = Depends(get_db),
):
    """Register a new toll plaza / emergency contact.

    ⚠️  Only register verified phone numbers. Set is_test_contact=false only
    after confirming the number belongs to an authorized emergency operator.
    """
    contact = TollContact(
        name=payload.name,
        highway=payload.highway,
        location_description=payload.location_description,
        km_marker=payload.km_marker,
        phone_number=payload.phone_number,
        latitude=payload.latitude,
        longitude=payload.longitude,
        is_active=payload.is_active,
        is_default=payload.is_default,
        is_test_contact=payload.is_test_contact,
        notes=payload.notes,
    )
    db.add(contact)
    await db.flush()
    await db.refresh(contact)
    logger.info(
        f"[TollContact] Created: {contact.name} ({contact.phone_number}) "
        f"[test={contact.is_test_contact}]"
    )
    return contact


@router.get("/nearby")
async def list_nearby_contacts(
    lat: float,
    lon: float,
    radius_km: float = 30.0,
    active_only: bool = True,
    db: AsyncSession = Depends(get_db),
):
    """Return all registered toll contacts within radius_km, sorted nearest first."""
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid GPS coordinates provided for nearby search",
        )

    q = select(TollContact)
    if active_only:
        q = q.where(TollContact.is_active == True)
    result = await db.execute(q)
    contacts = list(result.scalars().all())

    eligible_contacts = []
    for c in contacts:
        if c.latitude is not None and c.longitude is not None:
            if -90.0 <= c.latitude <= 90.0 and -180.0 <= c.longitude <= 180.0:
                dist = _haversine_km(lat, lon, c.latitude, c.longitude)
                if dist <= radius_km:
                    c_out = TollContactOut.model_validate(c).model_dump()
                    c_out["distance_km"] = round(dist, 2)
                    eligible_contacts.append(c_out)

    eligible_contacts.sort(key=lambda x: x["distance_km"])
    return {
        "user_lat": lat,
        "user_lon": lon,
        "radius_km": radius_km,
        "count": len(eligible_contacts),
        "contacts": eligible_contacts,
    }


@router.get("/nearest")
async def find_nearest_contact(
    lat: float,
    lon: float,
    db: AsyncSession = Depends(get_db),
):
    """Return the nearest active toll contact to given GPS coordinates.

    Query params:
      lat — vehicle latitude
      lon — vehicle longitude

    Returns the nearest active contact (with GPS coordinates configured),
    plus distance in kilometres. Falls back to the default contact if no
    GPS-enabled contacts exist.
    """
    # Fetch all active contacts
    result = await db.execute(
        select(TollContact).where(TollContact.is_active == True)
    )
    contacts = list(result.scalars().all())

    if not contacts:
        raise HTTPException(
            status_code=404,
            detail="No active toll contacts registered. Seed demo data or add contacts first.",
        )

    # Find nearest among those with GPS coordinates
    gps_contacts = [c for c in contacts if c.latitude is not None and c.longitude is not None]
    if gps_contacts:
        best = min(
            gps_contacts,
            key=lambda c: _haversine_km(lat, lon, c.latitude, c.longitude),
        )
        dist = _haversine_km(lat, lon, best.latitude, best.longitude)
        return {
            "contact": TollContactOut.model_validate(best),
            "distance_km": round(dist, 2),
            "selection_method": "GPS_NEAREST",
        }

    # Fall back to default contact
    default = next((c for c in contacts if c.is_default), None) or contacts[0]
    return {
        "contact": TollContactOut.model_validate(default),
        "distance_km": None,
        "selection_method": "DEFAULT_FALLBACK",
        "note": "No contacts have GPS coordinates. Falling back to default contact.",
    }


@router.get("/{contact_id}", response_model=TollContactOut)
async def get_toll_contact(contact_id: str, db: AsyncSession = Depends(get_db)):
    """Retrieve a single toll contact by ID."""
    result = await db.execute(
        select(TollContact).where(TollContact.id == contact_id)
    )
    contact = result.scalar_one_or_none()
    if not contact:
        raise HTTPException(status_code=404, detail="Toll contact not found")
    return contact


@router.put("/{contact_id}", response_model=TollContactOut)
async def update_toll_contact(
    contact_id: str,
    payload: TollContactUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Update a toll contact's details."""
    result = await db.execute(
        select(TollContact).where(TollContact.id == contact_id)
    )
    contact = result.scalar_one_or_none()
    if not contact:
        raise HTTPException(status_code=404, detail="Toll contact not found")

    update_data = payload.model_dump(exclude_none=True)
    for field, value in update_data.items():
        setattr(contact, field, value)
    contact.updated_at = datetime.now(timezone.utc)

    await db.flush()
    await db.refresh(contact)
    logger.info(
        f"[TollContact] Updated: {contact.name} ({contact.phone_number}) id={contact_id}"
    )
    return contact


@router.delete("/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_toll_contact(contact_id: str, db: AsyncSession = Depends(get_db)):
    """Delete a toll contact (permanent). Consider setting is_active=False instead."""
    result = await db.execute(
        select(TollContact).where(TollContact.id == contact_id)
    )
    contact = result.scalar_one_or_none()
    if not contact:
        raise HTTPException(status_code=404, detail="Toll contact not found")
    await db.delete(contact)
    await db.flush()
    logger.info(f"[TollContact] Deleted: {contact_id}")


@router.post("/seed-demo", status_code=201)
async def seed_demo_contacts(db: AsyncSession = Depends(get_db)):
    """Seed the toll_contacts table with labelled demo/test contacts.

    ⚠️  Demo contacts use placeholder phone numbers. They are marked
    is_test_contact=True and will never receive real SMS unless you update
    the phone numbers and change is_test_contact to False.

    Safe to call multiple times — skips contacts that already exist by name.
    """
    seeded = []
    skipped = []

    for data in DEMO_CONTACTS:
        exists_res = await db.execute(
            select(TollContact).where(TollContact.name == data["name"])
        )
        if exists_res.scalar_one_or_none():
            skipped.append(data["name"])
            continue

        contact = TollContact(**data)
        db.add(contact)
        seeded.append(data["name"])

    await db.flush()
    logger.info(f"[TollContact] Seeded {len(seeded)} demo contacts. Skipped {len(skipped)}.")

    return {
        "seeded": seeded,
        "skipped": skipped,
        "note": (
            "These are DEMO contacts with PLACEHOLDER phone numbers. "
            "All marked is_test_contact=True. "
            "Replace phone numbers with verified contacts and set is_test_contact=False "
            "before enabling real SMS delivery."
        ),
    }


@router.post("/{contact_id}/test-sms")
async def send_test_sms_to_contact(
    contact_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Send a simulated (test) SMS to a specific toll contact.

    This endpoint always operates in SIMULATION mode regardless of
    EMERGENCY_SMS_TEST_MODE configuration. It is designed for verifying
    contact configuration without dispatching a real SMS.

    To send a REAL test SMS, configure EMERGENCY_SMS_ENABLED=true,
    EMERGENCY_SMS_TEST_MODE=false, and use the actual emergency trigger flow.
    """
    from app.core.config import settings

    result = await db.execute(
        select(TollContact).where(TollContact.id == contact_id)
    )
    contact = result.scalar_one_or_none()
    if not contact:
        raise HTTPException(status_code=404, detail="Toll contact not found")

    if not contact.is_active:
        raise HTTPException(
            status_code=400,
            detail=f"Contact '{contact.name}' is inactive. Activate it before sending test SMS.",
        )

    # Simulate the SMS body
    now = datetime.now(timezone.utc)
    test_body = (
        f"[SIMULATED TEST] DAMS EMERGENCY ALERT\n\n"
        f"Contact: {contact.name}\n"
        f"Highway: {contact.highway or 'N/A'}\n"
        f"Phone: {contact.phone_number}\n"
        f"Simulated at: {now.isoformat()}\n\n"
        f"This is a configuration test. No real emergency exists.\n"
        f"If you received this as a real SMS, please check your DAMS configuration."
    )

    from_number = settings.TWILIO_PHONE_NUMBER or "NOT_CONFIGURED"
    credentials_ok = bool(
        settings.TWILIO_ACCOUNT_SID
        and settings.TWILIO_AUTH_TOKEN
        and settings.TWILIO_PHONE_NUMBER
    )

    logger.info(
        f"[TollContact TEST SMS] SIMULATED to {contact.phone_number} "
        f"({contact.name})\nBody:\n{test_body}"
    )

    return {
        "simulated": True,
        "contact_id": contact_id,
        "contact_name": contact.name,
        "to_number": contact.phone_number,
        "from_number": from_number,
        "sms_body": test_body,
        "credentials_configured": credentials_ok,
        "message": (
            "Test SMS simulated (not sent to carrier). "
            f"Twilio credentials {'configured' if credentials_ok else 'NOT configured — real SMS would fail'}."
        ),
        "timestamp": now.isoformat(),
    }

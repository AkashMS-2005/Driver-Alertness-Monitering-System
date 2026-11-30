"""Backend configuration — reads from environment variables and .env file."""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from backend root BEFORE pydantic-settings reads anything
_env_path = Path(__file__).resolve().parent.parent.parent / ".env"
if _env_path.exists():
    load_dotenv(_env_path, override=True)


def _parse_backoff() -> list[int]:
    raw = os.getenv("AI_RECONNECT_BACKOFF_SECONDS", "2,5,10,20")
    return [int(x.strip()) for x in raw.split(",")]


def _parse_cors() -> list[str]:
    raw = os.getenv(
        "CORS_ORIGINS",
        # Vite dev server auto-increments the port when the default is taken.
        # All common Vite ports (5173–5180) are allowed in development.
        # In production, set CORS_ORIGINS in backend/.env to your actual domain.
        "http://localhost:5173,http://localhost:5174,http://localhost:5175,"
        "http://localhost:5176,http://localhost:5177,http://localhost:5178,"
        "http://127.0.0.1:5173,http://127.0.0.1:5174,http://127.0.0.1:5175,"
        "http://127.0.0.1:5176,http://127.0.0.1:5177,http://127.0.0.1:5178"
    )
    return [x.strip() for x in raw.split(",")]


class Settings:
    """Application settings for the backend (Laptop 2)."""

    # Database
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql+asyncpg://smartdrive:smartdrive_secret@localhost:5432/smartdrive_guardian",
    )
    DATABASE_URL_SYNC: str = os.getenv(
        "DATABASE_URL_SYNC",
        "postgresql://smartdrive:smartdrive_secret@localhost:5432/smartdrive_guardian",
    )

    # AI Service connection (Laptop 1)
    AI_SERVER_HOST: str = os.getenv("AI_SERVER_HOST", "192.168.1.101")
    AI_SERVER_PORT: int = int(os.getenv("AI_SERVER_PORT", "8001"))
    AI_HEARTBEAT_TIMEOUT_SECONDS: int = int(
        os.getenv("AI_HEARTBEAT_TIMEOUT_SECONDS", "8")
    )
    AI_RECONNECT_BACKOFF_SECONDS: list[int] = _parse_backoff()

    # Server
    BACKEND_HOST: str = os.getenv("BACKEND_HOST", "0.0.0.0")
    BACKEND_PORT: int = int(os.getenv("BACKEND_PORT", "8000"))

    # Security
    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev-secret-key-change-in-production")
    CORS_ORIGINS: list[str] = _parse_cors()

    # Emergency Engine — configurable thresholds
    # EMERGENCY_COOLDOWN_SECONDS: wait time before a new emergency can fire after
    #   the previous one was CANCELLED or RESOLVED.
    EMERGENCY_COOLDOWN_SECONDS: int = int(
        os.getenv("EMERGENCY_COOLDOWN_SECONDS", "60")
    )
    # RECOVERY_CONFIRMATION_SECONDS: continuous NORMAL + drowsiness <= 50% window
    #   required before the emergency transitions to DRIVER_RECOVERED.
    RECOVERY_CONFIRMATION_SECONDS: int = int(
        os.getenv("RECOVERY_CONFIRMATION_SECONDS", "10")
    )

    # SMS / Highway Assistance Communication (Twilio)
    TWILIO_ACCOUNT_SID: str = os.getenv("TWILIO_ACCOUNT_SID", "")
    TWILIO_AUTH_TOKEN: str = os.getenv("TWILIO_AUTH_TOKEN", "")
    TWILIO_PHONE_NUMBER: str = os.getenv("TWILIO_PHONE_NUMBER", "")
    TOLL_ASSISTANCE_PHONE_NUMBER: str = os.getenv("TOLL_ASSISTANCE_PHONE_NUMBER", "")
    TWILIO_STATUS_CALLBACK_URL: str = os.getenv("TWILIO_STATUS_CALLBACK_URL", "")
    TWILIO_WEBHOOK_VALIDATE_SIGNATURE: bool = (
        os.getenv("TWILIO_WEBHOOK_VALIDATE_SIGNATURE", "false").lower() == "true"
    )

    # Emergency SMS gate-controls
    # EMERGENCY_SMS_ENABLED: master switch — set to "true" to enable real SMS dispatch.
    #   Defaults to False for safety in development.
    EMERGENCY_SMS_ENABLED: bool = (
        os.getenv("EMERGENCY_SMS_ENABLED", "false").lower() == "true"
    )
    # EMERGENCY_SMS_TEST_MODE: when True, formats and logs the full SMS body but
    #   does NOT send it to any carrier. Recorded in DB with status SMS_SIMULATED.
    #   Has no effect if EMERGENCY_SMS_ENABLED is False.
    EMERGENCY_SMS_TEST_MODE: bool = (
        os.getenv("EMERGENCY_SMS_TEST_MODE", "true").lower() == "true"
    )
    # EMERGENCY_SMS_RECIPIENT_OVERRIDE / SMS_TEST_RECIPIENT:
    #   When test-recipient mode is enabled, sends to this number instead of the
    #   registered highway toll contact.
    EMERGENCY_SMS_RECIPIENT_OVERRIDE: str = os.getenv(
        "EMERGENCY_SMS_RECIPIENT_OVERRIDE", ""
    )
    SMS_TEST_RECIPIENT: str = os.getenv(
        "SMS_TEST_RECIPIENT", ""
    )
    SMS_TEST_RECIPIENT_MODE: bool = (
        os.getenv("SMS_TEST_RECIPIENT_MODE", "false").lower() == "true"
    )

    # SMS_PROVIDER: "twilio" or "msg91"
    SMS_PROVIDER: str = os.getenv("SMS_PROVIDER", "twilio").lower()

    # Twilio trial options
    TWILIO_USE_TRIAL_TEMPLATE: bool = (
        os.getenv("TWILIO_USE_TRIAL_TEMPLATE", "true").lower() == "true"
    )

    # MSG91 provider options (India official SMS gateway)
    MSG91_AUTH_KEY: str = os.getenv("MSG91_AUTH_KEY", "")
    MSG91_TEMPLATE_ID: str = os.getenv("MSG91_TEMPLATE_ID", "")
    MSG91_SENDER_ID: str = os.getenv("MSG91_SENDER_ID", "")

    # Public Application URL for SMS notification link
    PUBLIC_APP_URL: str = os.getenv("PUBLIC_APP_URL", "http://10.69.155.132:5174/")
    DRIVER_NAME: str = os.getenv("DRIVER_NAME", "")


    @property
    def ai_ws_url(self) -> str:
        """Full WebSocket URL to connect to the AI service on Laptop 1."""
        return f"ws://{self.AI_SERVER_HOST}:{self.AI_SERVER_PORT}/ws/ai"


settings = Settings()

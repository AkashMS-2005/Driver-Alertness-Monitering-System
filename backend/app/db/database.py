"""SQLAlchemy async database engine and session management."""

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from app.core.config import settings


def _make_engine():
    """Create an async engine with settings appropriate for the configured database.

    SQLite does not support pool_size/max_overflow — use NullPool instead.
    PostgreSQL uses the default pool with explicit sizing.
    """
    url = settings.DATABASE_URL
    if url.startswith("sqlite"):
        from sqlalchemy.pool import StaticPool
        return create_async_engine(
            url,
            echo=False,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    else:
        return create_async_engine(
            url,
            echo=False,
            pool_size=10,
            max_overflow=20,
            pool_pre_ping=True,
        )


engine = _make_engine()

async_session = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""
    pass


async def get_db() -> AsyncSession:
    """FastAPI dependency — yields an async database session."""
    async with async_session() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


def _migrate_sqlite_columns(sync_conn):
    """Ensure newly added columns exist in existing SQLite databases."""
    from sqlalchemy import inspect, text

    inspector = inspect(sync_conn)
    tables = inspector.get_table_names()

    if "emergency_events" in tables:
        existing_cols = {col["name"] for col in inspector.get_columns("emergency_events")}
        new_cols = [
            ("owner_id", "VARCHAR(36)"),
            ("trigger_source", "VARCHAR(20) DEFAULT 'MANUAL'"),
            ("place_name", "VARCHAR(200)"),
            ("microsleep_count", "INTEGER DEFAULT 0"),
            ("drowsiness_percentage", "FLOAT DEFAULT 0.0"),
            ("triggered_at", "DATETIME"),
            ("response_source", "VARCHAR(20)"),
            ("assistance_response_status", "VARCHAR(30)"),
            ("response_message", "TEXT"),
            ("responded_at", "DATETIME"),
            ("cancelled_at", "DATETIME"),
            ("cancelled_reason", "TEXT"),
        ]
        for col_name, col_type in new_cols:
            if col_name not in existing_cols:
                sync_conn.execute(text(f"ALTER TABLE emergency_events ADD COLUMN {col_name} {col_type}"))

    if "highway_assistances" in tables:
        existing_cols = {col["name"] for col in inspector.get_columns("highway_assistances")}
        new_cols = [
            ("emergency_id", "VARCHAR(36)"),
            ("assistance_name", "VARCHAR(200)"),
            ("distance_km", "FLOAT"),
        ]
        for col_name, col_type in new_cols:
            if col_name not in existing_cols:
                sync_conn.execute(text(f"ALTER TABLE highway_assistances ADD COLUMN {col_name} {col_type}"))

    if "emergency_sms_logs" in tables:
        existing_cols = {col["name"] for col in inspector.get_columns("emergency_sms_logs")}
        new_cols = [
            ("error_message", "TEXT"),
            ("delivery_updated_at", "DATETIME"),
            ("assistance_phone_number", "VARCHAR(30)"),
            ("assistance_response_status", "VARCHAR(30)"),
            ("assistance_response_message", "TEXT"),
            ("assistance_responded_at", "DATETIME"),
        ]
        for col_name, col_type in new_cols:
            if col_name not in existing_cols:
                sync_conn.execute(text(f"ALTER TABLE emergency_sms_logs ADD COLUMN {col_name} {col_type}"))

    if "trips" in tables:
        existing_cols = {col["name"] for col in inspector.get_columns("trips")}
        new_cols = [
            ("trip_name", "VARCHAR(100)"),
            ("source", "VARCHAR(255)"),
            ("destination", "VARCHAR(255)"),
            ("intermediate_stops", "VARCHAR(1000)"),
        ]
        for col_name, col_type in new_cols:
            if col_name not in existing_cols:
                sync_conn.execute(text(f"ALTER TABLE trips ADD COLUMN {col_name} {col_type}"))

    if "safety_events" in tables:
        cols = inspector.get_columns("safety_events")
        existing_cols = {col["name"] for col in cols}
        trip_col = next((c for c in cols if c["name"] == "trip_id"), None)
        # If trip_id has NOT NULL constraint in existing SQLite table, rebuild it so trip_id can be nullable
        if trip_col and not trip_col.get("nullable", True):
            sync_conn.execute(text("PRAGMA foreign_keys=OFF"))
            sync_conn.execute(text("""
                CREATE TABLE IF NOT EXISTS safety_events_new (
                    id VARCHAR(36) PRIMARY KEY,
                    trip_id VARCHAR(36) REFERENCES trips(id) ON DELETE SET NULL,
                    vehicle_id VARCHAR(36) REFERENCES vehicles(id) ON DELETE SET NULL,
                    event_type VARCHAR(50) NOT NULL,
                    risk_level VARCHAR(20) NOT NULL,
                    driver_status VARCHAR(30) NOT NULL,
                    distraction_status VARCHAR(30) DEFAULT 'Normal',
                    prev_state VARCHAR(50),
                    new_state VARCHAR(50),
                    description TEXT,
                    fatigue_level INTEGER,
                    ear FLOAT,
                    mar FLOAT,
                    perclos FLOAT,
                    speed_kmh FLOAT,
                    latitude FLOAT,
                    longitude FLOAT,
                    timestamp DATETIME NOT NULL
                )
            """))
            sync_conn.execute(text("""
                INSERT OR IGNORE INTO safety_events_new (
                    id, trip_id, vehicle_id, event_type, risk_level, driver_status,
                    distraction_status, description, fatigue_level, speed_kmh, latitude, longitude, timestamp
                )
                SELECT
                    id, trip_id, vehicle_id, event_type, risk_level, driver_status,
                    distraction_status, description, fatigue_level, speed_kmh, latitude, longitude, timestamp
                FROM safety_events
            """))
            sync_conn.execute(text("DROP TABLE safety_events"))
            sync_conn.execute(text("ALTER TABLE safety_events_new RENAME TO safety_events"))
            sync_conn.execute(text("PRAGMA foreign_keys=ON"))
        else:
            new_cols = [
                ("prev_state", "VARCHAR(50)"),
                ("new_state", "VARCHAR(50)"),
                ("ear", "FLOAT"),
                ("mar", "FLOAT"),
                ("perclos", "FLOAT"),
            ]
            for col_name, col_type in new_cols:
                if col_name not in existing_cols:
                    sync_conn.execute(text(f"ALTER TABLE safety_events ADD COLUMN {col_name} {col_type}"))



async def init_db():
    """Create all tables (used in development; use Alembic in production)."""
    from app.models.owner import Owner
    from app.models.vehicle import Vehicle
    from app.models.trip import Trip
    from app.models.location import Location
    from app.models.safety_event import SafetyEvent
    from app.models.highway_assistance import HighwayAssistance
    from app.models.emergency_event import EmergencyEvent
    from app.models.emergency_sms_log import EmergencySmsLog
    from app.models.toll_contact import TollContact

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        if settings.DATABASE_URL.startswith("sqlite"):
            await conn.run_sync(_migrate_sqlite_columns)


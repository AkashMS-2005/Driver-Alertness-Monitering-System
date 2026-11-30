"""
reset_default_owner.py — Reset the seeded default owner password.
Run this once from the backend directory:
  ..\\.venv\\Scripts\\python.exe reset_default_owner.py
"""
import asyncio
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent))

from app.core.security import hash_password, verify_password
from app.db.database import async_session, init_db
from app.models.owner import Owner
from sqlalchemy import select


async def main():
    print("Initialising DB ...")
    await init_db()

    async with async_session() as session:
        result = await session.execute(select(Owner).where(Owner.email == "owner@smartdrive.local"))
        owner = result.scalar_one_or_none()

        if not owner:
            print("Default owner not found. The backend will seed one on next startup.")
            return

        print(f"Found owner: {owner.name} ({owner.email})")

        # Verify current password
        current_ok = verify_password("smartdrive123", owner.password_hash)
        print(f"Current password 'smartdrive123' works: {current_ok}")

        if not current_ok:
            print("Resetting password to 'smartdrive123' ...")
            owner.password_hash = hash_password("smartdrive123")
            await session.commit()
            print("Password reset successfully.")
            verify_ok = verify_password("smartdrive123", owner.password_hash)
            print(f"Verification after reset: {verify_ok}")
        else:
            print("Password is already correct — no reset needed.")

asyncio.run(main())


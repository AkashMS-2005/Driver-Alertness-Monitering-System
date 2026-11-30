"""
db_cleanup.py — Clean up dummy test accounts and fix the DB.
Run from backend directory:
  ..\\.venv\\Scripts\\python.exe db_cleanup.py
"""
import asyncio, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from app.db.database import engine, init_db
from sqlalchemy import text

async def main():
    await init_db()

    async with engine.begin() as conn:
        # 1. Find all dummy-owner IDs
        rows = (await conn.execute(
            text("SELECT id FROM owners WHERE password_hash = 'dummy'")
        )).fetchall()
        dummy_ids = [r[0] for r in rows]
        print(f"Found {len(dummy_ids)} dummy accounts.")
        if not dummy_ids:
            print("Nothing to clean.")
            return

        # Build placeholder string
        ph = ",".join(f"'{i}'" for i in dummy_ids)

        # 2. Null-out vehicle.owner_id for dummy owners
        await conn.execute(text(
            f"UPDATE vehicles SET owner_id = NULL WHERE owner_id IN ({ph})"
        ))
        print("  Cleared vehicle.owner_id references.")

        # 3. Delete alerts referencing dummy owners
        await conn.execute(text(
            f"DELETE FROM alerts WHERE owner_id IN ({ph})"
        ))
        print("  Deleted alerts for dummy owners.")

        # 4. Delete dummy owners
        result = await conn.execute(text(
            f"DELETE FROM owners WHERE id IN ({ph})"
        ))
        print(f"  Deleted {result.rowcount} dummy owner rows.")

    print("\nDone. Remaining real accounts:")
    async with engine.connect() as conn:
        rows = (await conn.execute(
            text("SELECT email, substr(password_hash,1,10) as hash_prefix, created_at FROM owners ORDER BY created_at")
        )).fetchall()
        for r in rows:
            print(f"  {r[0]:45s}  hash={r[1]}  created={r[2]}")

asyncio.run(main())


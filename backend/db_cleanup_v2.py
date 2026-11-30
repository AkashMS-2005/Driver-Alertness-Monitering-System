"""
db_cleanup_v2.py — Clean up dummy test accounts using direct sqlite3 (bypasses SQLAlchemy constraints).
Run from backend directory:
  ..\\.venv\\Scripts\\python.exe db_cleanup_v2.py
"""
import sqlite3, os, pathlib

DB_PATH = pathlib.Path(__file__).parent / "smartdrive.db"
print(f"DB: {DB_PATH}")

conn = sqlite3.connect(str(DB_PATH))
conn.execute("PRAGMA foreign_keys = OFF")
cur = conn.cursor()

# 1. Find dummy owner IDs
cur.execute("SELECT id, email FROM owners WHERE password_hash = 'dummy'")
dummies = cur.fetchall()
print(f"Found {len(dummies)} dummy accounts")
if not dummies:
    print("Nothing to clean.")
    conn.close()
    exit(0)

dummy_ids = [r[0] for r in dummies]
ph = ",".join(f"'{i}'" for i in dummy_ids)

# 2. Delete vehicles belonging to dummy owners
cur.execute(f"DELETE FROM vehicles WHERE owner_id IN ({ph})")
print(f"  Deleted {cur.rowcount} vehicles")

# 3. Delete alerts belonging to dummy owners (table may not exist in all versions)
try:
    cur.execute(f"DELETE FROM alerts WHERE owner_id IN ({ph})")
    print(f"  Deleted {cur.rowcount} alerts")
except sqlite3.OperationalError as e:
    print(f"  alerts table skip: {e}")

# 4. Delete the dummy owners
cur.execute(f"DELETE FROM owners WHERE password_hash = 'dummy'")
print(f"  Deleted {cur.rowcount} dummy owner rows")

conn.commit()
conn.execute("PRAGMA foreign_keys = ON")
conn.close()

print("\n✓ Cleanup done. Remaining accounts:")
conn2 = sqlite3.connect(str(DB_PATH))
for row in conn2.execute("SELECT email, substr(password_hash,1,15), created_at FROM owners ORDER BY created_at"):
    print(f"  {row[0]:45s}  hash_prefix={row[1]}  created={row[2]}")
conn2.close()


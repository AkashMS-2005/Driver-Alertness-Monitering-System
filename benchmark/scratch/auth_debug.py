import httpx, asyncio, random, json, sys

async def test():
    base = "http://localhost:8000"
    async with httpx.AsyncClient(base_url=base, timeout=10) as c:

        # ── 1. Health check ──────────────────────────────────────────
        print("=== HEALTH CHECK ===")
        try:
            r = await c.get("/health")
            print(f"  {r.status_code} {r.text[:300]}")
        except Exception as e:
            print(f"  FAIL: {e}")
            print("  Backend is NOT running. Start it first.")
            return

        # ── 2. Login with seeded default ──────────────────────────────
        print("\n=== LOGIN (default seeded owner) ===")
        r = await c.post("/api/v1/owners/login",
            json={"email": "owner@smartdrive.local", "password": "smartdrive123"})
        print(f"  Status: {r.status_code}")
        body = r.json()
        print(f"  Body:   {json.dumps(body, indent=2)[:500]}")

        # ── 3. Register new user ──────────────────────────────────────
        rnd = random.randint(1000, 9999)
        test_email = f"debugtest{rnd}@example.com"
        print(f"\n=== REGISTER (new user: {test_email}) ===")
        r2 = await c.post("/api/v1/owners/register",
            json={"name": "Debug Test User", "email": test_email,
                  "phone": "+911234567890", "password": "TestPass123"})
        print(f"  Status: {r2.status_code}")
        body2 = r2.json()
        print(f"  Body:   {json.dumps(body2, indent=2)[:500]}")

        # ── 4. Login with newly registered user ───────────────────────
        print(f"\n=== LOGIN (newly registered user) ===")
        r3 = await c.post("/api/v1/owners/login",
            json={"email": test_email, "password": "TestPass123"})
        print(f"  Status: {r3.status_code}")
        body3 = r3.json()
        print(f"  Body:   {json.dumps(body3, indent=2)[:500]}")

        # ── 5. CORS preflight simulation ─────────────────────────────
        print(f"\n=== CORS CHECK (Origin: http://192.168.158.192:5174) ===")
        r4 = await c.options("/api/v1/owners/login",
            headers={
                "Origin": "http://192.168.158.192:5174",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Content-Type",
            })
        print(f"  Status: {r4.status_code}")
        print(f"  Access-Control-Allow-Origin: {r4.headers.get('access-control-allow-origin', 'MISSING')}")
        print(f"  Access-Control-Allow-Methods: {r4.headers.get('access-control-allow-methods', 'MISSING')}")

asyncio.run(test())


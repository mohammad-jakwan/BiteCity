"""Several nights at once, each with a 30-request out-of-order rush on one account plus duplicates.

    python tests/load_test.py http://localhost:8000
"""
import asyncio, json, random, sys, time, uuid
import httpx

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://localhost:8000"
CUST = {"id": "C-1", "segment": "SALARIED", "age_band": "26-35", "account_age_days": 1000,
        "last_active_days": 1, "avg_monthly_out": 30000, "home_geo": "Dhaka"}


def ts(sec):
    m, s = divmod(sec, 60)
    return f"2026-12-10T22:{m:02d}:{s:02d}+06:00"


async def night(c, k, lat):
    sid = f"L{k}-{uuid.uuid4().hex[:6]}"
    rules = {"version": "L", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [
        {"id": "R1", "priority": 10, "enabled": True,
         "text": "If the account has already sent 3 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, hold it for the analysts as mule activity, and keep checking the rest."}]}
    start = {"session_id": sid, "seq": 1, "type": "SESSION_START", "ts": ts(0), "received_at": ts(0),
             "config": {"night_start": ts(0), "night_end": ts(3000), "hold_capacity_per_hour": 4, "gap_timeout_ms": 1500,
                        "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 50000}], "rules": rules}}
    r = await c.post(BASE + "/decide", content=json.dumps(start))
    assert r.status_code == 200, r.text
    evs = []
    for i in range(2, 32):
        evs.append({"session_id": sid, "seq": i, "type": "TRANSFER", "ts": ts(i * 5), "received_at": ts(i * 5 + 1),
                    "customer": CUST, "account_id": "A-1", "amount": 3000, "rail": "NPSB", "device_id": "D-1", "geo": "Dhaka",
                    "counterparty": {"account_id": "X-1", "bank": "B", "name": "N", "first_seen": None}})
    order = evs[:] + random.sample(evs, 5)        # 5 duplicates
    random.shuffle(order)

    async def send(e, d):
        await asyncio.sleep(d)
        t = time.time()
        r = await c.post(BASE + "/decide", content=json.dumps(e))
        lat.append(time.time() - t)
        return e["seq"], r.status_code, r.json()
    res = await asyncio.gather(*(send(e, i * 0.003) for i, e in enumerate(order)))
    by = {}
    for seq, st, body in res:
        if seq in by and by[seq] != body:
            print("DUPLICATE MISMATCH", sid, seq)
        by[seq] = body
    bal = [by[s]["balance_after"] for s in range(2, 32)]
    decisions = [by[s]["decision"] for s in range(2, 32)]
    reasons = [by[s]["reason_codes"][0] for s in range(2, 32)]
    ok = min(bal) >= 0 and all(bal[i] <= bal[i - 1] for i in range(1, len(bal)))
    return ok, decisions.count("HOLD"), reasons.count("INSUFFICIENT_FUNDS"), reasons.count("HOLD_CAPACITY_EXCEEDED"), bal[-1]


async def main():
    lat = []
    async with httpx.AsyncClient(timeout=10, limits=httpx.Limits(max_connections=200)) as c:
        t = time.time()
        out = await asyncio.gather(*(night(c, k, lat) for k in range(6)))
        print("nights:", out)
        print(f"{len(lat)} requests in {time.time() - t:.2f}s; max latency {max(lat):.3f}s, avg {sum(lat) / len(lat):.3f}s")


asyncio.run(main())

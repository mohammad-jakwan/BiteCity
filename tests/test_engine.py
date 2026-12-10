"""Scenario tests for the engine (run against a live server).

    python tests/test_engine.py http://localhost:8000
"""
import asyncio
import json
import sys
import uuid

import httpx

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://localhost:8000"
FAILS = []

CUST = {"id": "C-1", "segment": "SALARIED", "age_band": "26-35", "account_age_days": 1000,
        "last_active_days": 1, "avg_monthly_out": 30000, "home_geo": "Dhaka"}
CUST2 = dict(CUST, id="C-2", home_geo="Khulna")


def ts(m, s=0):
    h = 22 + m // 60
    mm = m % 60
    day = 10
    if h >= 24:
        h -= 24
        day = 11
    return f"2026-12-{day:02d}T{h:02d}:{mm:02d}:{s:02d}+06:00"


def check(name, got, want):
    if got != want:
        FAILS.append(name)
        print(f"FAIL {name}: got {got!r} want {want!r}")
    else:
        print(f"ok   {name}")


class Night:
    def __init__(self, client, rules, accounts=None, capacity=5, default=None):
        self.c = client
        self.sid = "T-" + uuid.uuid4().hex[:8]
        self.seq = 1
        self.accounts = accounts or [{"account_id": "A-1", "customer_id": "C-1", "balance": 100000},
                                     {"account_id": "A-2", "customer_id": "C-2", "balance": 5000}]
        self.rules = {"version": "T", "default": default or {"decision": "APPROVE", "reason": "NONE"},
                      "rules": rules}
        self.capacity = capacity

    def ev(self, type_, minute, seq=None, **fields):
        if seq is None:
            self.seq += 1
            seq = self.seq
        e = {"session_id": self.sid, "seq": seq, "type": type_, "ts": ts(minute), "received_at": ts(minute, 2)}
        e.update(fields)
        return e

    async def start(self):
        e = {"session_id": self.sid, "seq": 1, "type": "SESSION_START", "ts": ts(0), "received_at": ts(0),
             "config": {"night_start": ts(0), "night_end": ts(300), "hold_capacity_per_hour": self.capacity,
                        "gap_timeout_ms": 1500, "accounts": self.accounts, "rules": self.rules}}
        return await self.send(e)

    async def send(self, e, raw=None):
        r = await self.c.post(BASE + "/decide", content=raw if raw is not None else json.dumps(e))
        return r.status_code, r.json()


def transfer(n, minute, amount, cp="X-9", first_seen=None, rail="NPSB", acct="A-1", cust=CUST, memo=None, seq=None, device="D-1"):
    f = dict(customer=cust, account_id=acct, amount=amount, rail=rail, device_id=device, geo="Dhaka",
             counterparty={"account_id": cp, "bank": "B", "name": "N", "first_seen": first_seen})
    if memo is not None:
        f["memo"] = memo
    return n.ev("TRANSFER", minute, seq=seq, **f)


def R(id_, when, decision, reason="NONE", freeze=False, stop=False, priority=10, enabled=True):
    return {"id": id_, "priority": priority, "enabled": enabled, "text": "",
            "when": when, "then": {"decision": decision, "reason": reason, "freeze": freeze}, "stop": stop}


async def main():
    async with httpx.AsyncClient(timeout=15) as c:
        # ---------------- validation
        n = Night(c, [])
        check("start ack", (await n.start())[1]["decision"], "ACK")
        st, b = await n.send(None, raw="{not json")
        check("malformed", (st, b), (400, {"error": "MALFORMED_JSON"}))
        st, b = await n.send(None, raw="[1,2]")
        check("not object", (st, b), (400, {"error": "MALFORMED_JSON"}))
        e = transfer(n, 5, 100, seq=2); del e["amount"]
        check("missing amount", await n.send(e), (400, {"error": "MISSING_FIELD"}))
        e = transfer(n, 5, 100, seq=2); e["amount"] = None
        check("null amount", await n.send(e), (400, {"error": "MISSING_FIELD"}))
        for bad in (0, -5, "100", 10.5, True):
            e = transfer(n, 5, 100, seq=2); e["amount"] = bad
            check(f"invalid amount {bad!r}", await n.send(e), (400, {"error": "INVALID_FIELD"}))
        e = transfer(n, 5, 100, seq=2); e["rail"] = "SWIFT"
        check("bad rail", await n.send(e), (400, {"error": "INVALID_FIELD"}))
        e = transfer(n, 5, 100, seq=2); e["ts"] = "2026-12-10 22:05:00"
        check("bad ts", await n.send(e), (400, {"error": "INVALID_FIELD"}))
        e = transfer(n, 5, 100, seq=2); e["type"] = "WIRE"
        check("unknown type", await n.send(e), (400, {"error": "UNKNOWN_TYPE"}))
        e = transfer(n, 5, 100, seq=2); e["session_id"] = "nope"
        check("unknown session", await n.send(e), (400, {"error": "UNKNOWN_SESSION"}))
        e = transfer(n, 5, 100, seq=2, acct="A-404")
        check("unknown account", await n.send(e), (400, {"error": "UNKNOWN_ACCOUNT"}))
        e = transfer(n, 5, 100, seq=2, rail="INTERNAL", cp="A-404")
        check("unknown internal cp", await n.send(e), (400, {"error": "UNKNOWN_ACCOUNT"}))
        e = transfer(n, 5, 100, seq=2); del e["counterparty"]["first_seen"]
        check("first_seen key missing", await n.send(e), (400, {"error": "MISSING_FIELD"}))
        e = transfer(n, 5, 100, seq=2)
        st, b = await n.send(e)
        check("valid after invalids (seq 2 still free)", (st, b["decision"], b["balance_after"]), (200, "APPROVE", 99900))
        check("duplicate same payload", await n.send(e), (st, b))
        e2 = dict(e, amount=200)
        check("duplicate different payload", await n.send(e2), (409, {"error": "PAYLOAD_MISMATCH"}))
        e3 = dict(e, received_at=ts(5, 9))
        check("duplicate with other received_at", (await n.send(e3))[0], 200)

        # ---------------- out of order + gap timeout + stale
        n = Night(c, [])
        await n.start()
        e2 = transfer(n, 5, 1000, seq=2)
        e3 = transfer(n, 6, 1000, seq=3)
        r3, r2 = await asyncio.gather(n.send(e3), asyncio.sleep(0.05, result=None))
        # e3 alone waits for seq 2 then is given up after 1.5 s
        r2 = await n.send(e2)
        check("gap given up -> late copy stale", r2, (409, {"error": "STALE_SEQ"}))
        check("seq3 processed after gap", r3[1]["balance_after"], 99000)

        n = Night(c, [])
        await n.start()
        e2 = transfer(n, 5, 1000, seq=2)
        e3 = transfer(n, 6, 2000, seq=3)
        e4 = transfer(n, 7, 4000, seq=4)

        async def later(e, d):
            await asyncio.sleep(d)
            return await n.send(e)
        r4, r3, r2 = await asyncio.gather(later(e4, 0), later(e3, 0.05), later(e2, 0.1))
        check("ooo balances", [r2[1]["balance_after"], r3[1]["balance_after"], r4[1]["balance_after"]],
              [99000, 97000, 93000])

        # ---------------- ledger: funds, hold, verdicts, capacity, freeze, internal
        rules = [
            R("H", {"fact": "event.amount", "op": "gte", "value": 10000}, "HOLD", "MULE_ACTIVITY"),
            R("D", {"fact": "event.amount", "op": "gte", "value": 50000}, "DECLINE", "ACCOUNT_TAKEOVER", freeze=True, priority=20),
        ]
        n = Night(c, rules, capacity=2)
        await n.start()
        st, b = await n.send(transfer(n, 1, 20000))            # seq2 HOLD
        check("hold", (b["decision"], b["reason_codes"], b["matched_rules"], b["balance_after"]),
              ("HOLD", ["MULE_ACTIVITY"], ["H"], 80000))
        st, b = await n.send(n.ev("ANALYST_VERDICT", 2, ref_seq=2, verdict="FRAUD"))
        check("verdict ack", b, {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []})
        st, b = await n.send(transfer(n, 3, 100))              # seq4
        check("released after FRAUD", b["balance_after"], 99900)
        st, b = await n.send(transfer(n, 4, 15000))            # seq5 HOLD (2nd of hour)
        check("2nd hold", b["decision"], "HOLD")
        st, b = await n.send(transfer(n, 5, 15000))            # seq6 capacity exceeded -> APPROVE
        check("capacity exceeded", (b["decision"], b["reason_codes"], b["matched_rules"]),
              ("APPROVE", ["HOLD_CAPACITY_EXCEEDED"], ["H"]))
        check("capacity approve debits", b["balance_after"], 99900 - 15000 - 15000)
        st, b = await n.send(n.ev("ANALYST_VERDICT", 6, ref_seq=5, verdict="LEGIT"))
        st, b = await n.send(n.ev("ANALYST_VERDICT", 7, ref_seq=5, verdict="FRAUD"))   # already resolved
        st, b = await n.send(transfer(n, 8, 1))
        check("LEGIT captured, repeat ignored", b["balance_after"], 99900 - 30000 - 1)
        st, b = await n.send(transfer(n, 9, 60000))            # DECLINE + freeze (severity)
        check("decline+freeze", (b["decision"], b["reason_codes"], b["matched_rules"], b["actions"]),
              ("DECLINE", ["MULE_ACTIVITY", "ACCOUNT_TAKEOVER"], ["H", "D"], [{"type": "FREEZE", "account_id": "A-1"}]))
        st, b = await n.send(transfer(n, 10, 5))
        check("frozen", (b["decision"], b["reason_codes"], b["matched_rules"], b["actions"]),
              ("DECLINE", ["ACCOUNT_FROZEN"], [], []))
        st, b = await n.send(n.ev("SALARY_CREDIT", 11, customer=CUST, account_id="A-1", amount=1000, source="ACME"))
        check("credit into frozen", (b["decision"], b["reason_codes"], b["balance_after"]), ("APPROVE", ["NONE"], 99900 - 30001 + 1000))
        st, b = await n.send(transfer(n, 12, 999999, acct="A-2", cust=CUST2))
        check("insufficient", (b["decision"], b["reason_codes"], b["balance_after"]), ("DECLINE", ["INSUFFICIENT_FUNDS"], 5000))

        # internal transfers
        n = Night(c, [R("H", {"fact": "event.amount", "op": "gte", "value": 3000}, "HOLD", "MULE_ACTIVITY")])
        await n.start()
        st, b = await n.send(transfer(n, 1, 1000, rail="INTERNAL", cp="A-2"))
        st, b = await n.send(transfer(n, 2, 1, acct="A-2", cust=CUST2))
        check("internal approve credits receiver", b["balance_after"], 5000 + 1000 - 1)
        st, b = await n.send(transfer(n, 3, 3000, rail="INTERNAL", cp="A-2"))   # seq4 HOLD
        st, b = await n.send(transfer(n, 4, 1, acct="A-2", cust=CUST2))
        check("internal hold does not credit", b["balance_after"], 5999 - 1)
        await n.send(n.ev("ANALYST_VERDICT", 5, ref_seq=4, verdict="LEGIT"))
        st, b = await n.send(transfer(n, 6, 1, acct="A-2", cust=CUST2))
        check("internal LEGIT credits", b["balance_after"], 5998 + 3000 - 1)

        # confirmed fraud + features
        rules = [R("CF", {"fact": "counterparty.confirmed_fraud", "op": "eq", "value": True}, "DECLINE", "MULE_ACTIVITY"),
                 R("F", {"all": [{"fact": "f.out_count_10m", "op": "gte", "value": 0},
                                 {"fact": "f.last_memo", "op": "is_missing"},
                                 {"fact": "f.agents_90m", "op": "gte", "value": 0},
                                 {"fact": "f.out_sum_30m_inc", "op": "gte", "value": 0},
                                 {"fact": "f.tr_max_60m", "op": "gte", "value": 0},
                                 {"fact": "counterparty.first_seen_days", "op": "gte", "value": 0},
                                 {"fact": "txn.hour", "op": "gte", "value": 0},
                                 {"fact": "account.balance", "op": "gte", "value": 0},
                                 {"fact": "f.mins_since_out", "op": "gte", "value": 0}]}, "APPROVE", priority=20)]
        n = Night(c, rules)
        await n.start()
        st, b = await n.send(transfer(n, 0, 100, cp="X-BAD", memo="gift"))        # seq2 at 22:00
        st, b = await n.send(n.ev("ANALYST_VERDICT", 1, ref_seq=2, verdict="FRAUD"))
        st, b = await n.send(transfer(n, 10, 200, cp="X-BAD"))                    # seq4 at 22:10
        check("confirmed fraud", (b["decision"], b["matched_rules"]), ("DECLINE", ["CF"]))
        f = b["facts"]
        check("out_count_10m inclusive window", f.get("f.out_count_10m"), 1)
        check("last_memo", f.get("f.last_memo"), "gift")
        check("tr_max_60m", f.get("f.tr_max_60m"), 100)
        check("out_sum_30m_inc includes current", f.get("f.out_sum_30m_inc"), 300)
        check("agents on transfer is 0", f.get("f.agents_90m"), 0)
        check("first_seen_days missing", f.get("counterparty.first_seen_days", "absent"), None)
        check("txn.hour", f.get("txn.hour"), 22)
        check("account.balance before", f.get("account.balance"), 100000 - 100)
        check("mins_since_out", f.get("f.mins_since_out"), 10)
        check("confirmed_fraud fact", f.get("counterparty.confirmed_fraud"), True)
        st, b = await n.send(transfer(n, 11, 300, cp="X-OK", first_seen="2026-12-01"))
        f = b["facts"]
        check("last_memo missing when latest has none", f.get("f.last_memo", "absent"), None)
        check("first_seen_days", f.get("counterparty.first_seen_days"), 9)
        check("out_count_10m two", f.get("f.out_count_10m"), 1)


        # ---------------- review fixes
        n = Night(c, [R("M", {"fact": "f.last_memo", "op": "is_missing"}, "APPROVE")])
        await n.start()
        e = transfer(n, 1, 10, memo="x")
        raw = json.dumps(e).replace('"memo": "x"', '"memo": "\\ud800bad"')
        st, b = await n.send(None, raw=raw)
        check("lone surrogate memo accepted", st, 200)
        st, b = await n.send(transfer(n, 2, 10))
        check("later response echoing it is still 200", (st, b.get("facts", {}).get("f.last_memo") is not None), (200, True))
        st, b = await n.send(None, raw='{"session_id": "x", "seq": NaN}')
        check("NaN is malformed", (st, b), (400, {"error": "MALFORMED_JSON"}))
        e = transfer(n, 3, 10, seq=99); e["type"] = 5
        check("non-string type", await n.send(e), (400, {"error": "UNKNOWN_TYPE"}))
        e = transfer(n, 3, 10, seq=99, cust=CUST2)
        check("account of another customer", await n.send(e), (400, {"error": "INVALID_FIELD"}))
        e = transfer(n, 3, 10, seq=99, rail="INTERNAL", cp="A-1")
        check("internal to own account", await n.send(e), (400, {"error": "INVALID_FIELD"}))

        # two gaps in one wave resolve in about one gap timeout, not two
        n = Night(c, [])
        await n.start()
        e3 = transfer(n, 3, 100, seq=3)
        e5 = transfer(n, 5, 100, seq=5)
        import time as _t
        t0 = _t.time()
        r3, r5 = await asyncio.gather(n.send(e3), n.send(e5))
        took = _t.time() - t0
        check("two gaps given up together", (r3[0], r5[0], took < 2.4), (200, 200, True))
        check("late copies are stale", [(await n.send(transfer(n, 2, 100, seq=2)))[0], (await n.send(transfer(n, 4, 100, seq=4)))[0]], [409, 409])

    print()
    print("ALL OK" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}")


asyncio.run(main())

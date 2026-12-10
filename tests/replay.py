"""Replay a night file (like Night_Watch_Night_0.json) against a running service and grade it.

    python tests/replay.py http://localhost:8000 path/to/Night_Watch_Night_0.json [more files...]

Sequential deliveries are sent one by one. Out-of-order blocks are sent concurrently in the
file's wave order with a small stagger. Every graded field is compared like the real grader:
HTTP status / error code, decision, reason_codes, matched_rules, actions, balance_after and
each value inside facts.
"""
import asyncio
import json
import sys
import uuid

import httpx

GRADED = ["decision", "reason_codes", "matched_rules", "actions", "balance_after"]


def compare(exp_status, exp_body, status, body):
    problems = []
    if status != exp_status:
        problems.append(f"status {status} != {exp_status}")
        return problems
    if exp_status != 200:
        if body.get("error") != exp_body.get("error"):
            problems.append(f"error {body.get('error')} != {exp_body.get('error')}")
        return problems
    for k in GRADED:
        if k in exp_body and body.get(k) != exp_body.get(k):
            problems.append(f"{k}: got {body.get(k)!r} want {exp_body.get(k)!r}")
    for fk, fv in (exp_body.get("facts") or {}).items():
        got = (body.get("facts") or {}).get(fk, "<absent>")
        if got != fv or type(got) is not type(fv):
            problems.append(f"facts[{fk}]: got {got!r} want {fv!r}")
    return problems


async def post(client, base, event):
    r = await client.post(base + "/decide", content=json.dumps(event))
    try:
        body = r.json()
    except Exception:
        body = {"_raw": r.text}
    return r.status_code, body


async def run_night(base, night, fresh_session=True):
    deliveries = night["deliveries"]
    sid_map = {}
    if fresh_session:  # so a night can be replayed many times
        for d in deliveries:
            old = d["event"].get("session_id")
            if old is not None and old not in sid_map:
                sid_map[old] = f"{old}-{uuid.uuid4().hex[:6]}"
    waves = night.get("waves", [])
    total = passed = 0
    async with httpx.AsyncClient(timeout=10) as client:
        i = 0
        while i < len(deliveries):
            d = deliveries[i]
            if d.get("wave") == "ooo":
                block = d.get("block", 0)
                group = []
                while i < len(deliveries) and deliveries[i].get("wave") == "ooo" and deliveries[i].get("block", 0) == block:
                    group.append(deliveries[i])
                    i += 1
                order = waves[block]["order"] if block < len(waves) else [g["event"]["seq"] for g in group]
                by_seq = {}
                for g in group:
                    by_seq.setdefault(g["event"]["seq"], []).append(g)
                sends = []
                for s in order:
                    if by_seq.get(s):
                        sends.append(by_seq[s].pop(0))
                for rest in by_seq.values():
                    sends.extend(rest)

                async def send(g, delay):
                    await asyncio.sleep(delay)
                    ev = dict(g["event"])
                    if ev.get("session_id") in sid_map:
                        ev["session_id"] = sid_map[ev["session_id"]]
                    return g, await post(client, base, ev)
                results = await asyncio.gather(*(send(g, k * 0.03) for k, g in enumerate(sends)))
            else:
                ev = dict(d["event"])
                if ev.get("session_id") in sid_map:
                    ev["session_id"] = sid_map[ev["session_id"]]
                results = [(d, await post(client, base, ev))]
                i += 1
            for g, (status, body) in results:
                total += 1
                probs = compare(g.get("status", 200), g.get("body", {}), status, body)
                seq = g["event"].get("seq")
                if probs:
                    print(f"  FAIL seq={seq} type={g['event'].get('type')}: " + "; ".join(probs))
                else:
                    passed += 1
    return passed, total


async def main():
    base = sys.argv[1].rstrip("/")
    grand_p = grand_t = 0
    for path in sys.argv[2:]:
        night = json.load(open(path))
        p, t = await run_night(base, night)
        print(f"{path}: {p}/{t} deliveries fully correct")
        grand_p += p
        grand_t += t
    print(f"TOTAL {grand_p}/{grand_t}")


if __name__ == "__main__":
    asyncio.run(main())

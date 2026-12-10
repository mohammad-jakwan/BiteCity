"""Night Watch API: GET /health and POST /decide.

Run with ONE worker (all state lives in memory):
    uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
"""
import asyncio
import json
import logging
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from .keywords import MONEY
from .session import ACK, Session
from .validation import canonical, validate

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("nightwatch")

app = FastAPI(title="Night Watch")
SESSIONS = {}
SESSION_TTL_S = 6 * 3600   # forget a night 6 hours after its last event


def _resp(status, body):
    return Response(content=json.dumps(body, ensure_ascii=True, separators=(",", ":")),
                    status_code=status, media_type="application/json")


def _no_constants(name):
    raise ValueError(f"non-standard JSON constant {name}")   # NaN / Infinity are not JSON


def _err(status, code):
    return _resp(status, {"error": code})


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/")
async def root():
    return {"service": "night-watch", "status": "ok"}


@app.post("/decide")
async def decide(request: Request):
    raw = await request.body()
    try:
        ev = json.loads(raw, parse_constant=_no_constants)
    except Exception:
        return _err(400, "MALFORMED_JSON")
    if not isinstance(ev, dict):
        return _err(400, "MALFORMED_JSON")
    code = validate(ev)
    if code:
        return _err(400, code)

    sid, etype = ev["session_id"], ev["type"]
    if etype == "SESSION_START":
        return await _start(ev)

    s = SESSIONS.get(sid)
    if s is None:
        return _err(400, "UNKNOWN_SESSION")
    if etype in MONEY:
        acct = s.accounts.get(ev["account_id"])
        if acct is None:
            return _err(400, "UNKNOWN_ACCOUNT")
        if etype == "TRANSFER" and ev["rail"] == "INTERNAL":
            cp = ev["counterparty"]["account_id"]
            if cp not in s.accounts:
                return _err(400, "UNKNOWN_ACCOUNT")
            if cp == ev["account_id"]:                  # INTERNAL pays "another A- account"
                return _err(400, "INVALID_FIELD")
        if acct.get("customer_id") != ev["customer"]["id"]:   # always the account of the event's customer
            return _err(400, "INVALID_FIELD")
    status, body = await s.submit(ev)
    return _resp(status, body)


async def _start(ev):
    sid = ev["session_id"]
    s = SESSIONS.get(sid)
    if s is not None:
        done = s.responses.get(ev["seq"])
        if done is not None and done[2] == canonical(ev):
            return _resp(done[0], done[1])
        return _err(409, "PAYLOAD_MISMATCH")
    s = Session(ev)
    SESSIONS[sid] = s
    s.responses[ev["seq"]] = (200, dict(ACK), canonical(ev))
    # Give a slow (LLM) compile a head start; seq 2 waits for it anyway if needed.
    if not s.ruleset.final.done():
        try:
            await asyncio.wait_for(asyncio.shield(s.ruleset.final), timeout=6.0)
        except Exception:
            pass
    return _resp(200, dict(ACK))


async def _janitor():
    while True:
        await asyncio.sleep(300)
        now = time.time()
        for sid in [k for k, v in SESSIONS.items() if now - v.last_touch > SESSION_TTL_S]:
            SESSIONS.pop(sid, None)


@app.on_event("startup")
async def _startup():
    asyncio.ensure_future(_janitor())

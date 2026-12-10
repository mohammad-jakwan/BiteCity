"""Request validation (Problem Statement 7 and 8.4).

validate(body) -> None if the event is well-formed, else an error code string.
Session-dependent checks (UNKNOWN_SESSION, UNKNOWN_ACCOUNT, 409s) live in session.py.
"""
import re
from datetime import date, datetime

from .keywords import AGE_BANDS, ENTRY_MODES, EVENT_TYPES, RAILS, SEGMENTS, VERDICTS

TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+06:00$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class Bad(Exception):
    def __init__(self, code):
        self.code = code


def is_int(x):
    return type(x) is int


def is_str(x):
    return type(x) is str


def parse_ts(s):
    """'YYYY-MM-DDTHH:MM:SS+06:00' -> (seconds on a naive Dhaka clock, date). Raises on bad input."""
    if not is_str(s) or not TS_RE.match(s):
        raise ValueError("bad ts")
    dt = datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")
    secs = int((dt - datetime(1970, 1, 1)).total_seconds())
    return secs, dt.date()


def _need(obj, key):
    if key not in obj or obj[key] is None:
        raise Bad("MISSING_FIELD")
    return obj[key]


def _str(obj, key):
    v = _need(obj, key)
    if not is_str(v):
        raise Bad("INVALID_FIELD")
    return v


def _int(obj, key, minimum=None):
    v = _need(obj, key)
    if not is_int(v):
        raise Bad("INVALID_FIELD")
    if minimum is not None and v < minimum:
        raise Bad("INVALID_FIELD")
    return v


def _enum(obj, key, allowed):
    v = _need(obj, key)
    if not is_str(v) or v not in allowed:
        raise Bad("INVALID_FIELD")
    return v


def _obj(obj, key):
    v = _need(obj, key)
    if not isinstance(v, dict):
        raise Bad("INVALID_FIELD")
    return v


def _ts(obj, key):
    v = _need(obj, key)
    try:
        parse_ts(v)
    except Exception:
        raise Bad("INVALID_FIELD")
    return v


def _customer(ev):
    c = _obj(ev, "customer")
    _str(c, "id")
    _enum(c, "segment", SEGMENTS)
    _enum(c, "age_band", AGE_BANDS)
    _int(c, "account_age_days", 0)
    _int(c, "last_active_days", 0)
    _int(c, "avg_monthly_out", 0)
    _str(c, "home_geo")


def _amount(ev):
    _int(ev, "amount", 1)


def _optional_memo(ev):
    if "memo" in ev and ev["memo"] is not None and not is_str(ev["memo"]):
        raise Bad("INVALID_FIELD")


def _ruleset(v):
    if not isinstance(v, dict):
        raise Bad("INVALID_FIELD")
    if "rules" not in v or v["rules"] is None:
        raise Bad("MISSING_FIELD")
    if not isinstance(v["rules"], list):
        raise Bad("INVALID_FIELD")


def _session_start(ev):
    cfg = _obj(ev, "config")
    _ts(cfg, "night_start")
    _ts(cfg, "night_end")
    _int(cfg, "hold_capacity_per_hour", 0)
    _int(cfg, "gap_timeout_ms", 0)
    accts = _need(cfg, "accounts")
    if not isinstance(accts, list):
        raise Bad("INVALID_FIELD")
    for a in accts:
        if not isinstance(a, dict):
            raise Bad("INVALID_FIELD")
        _str(a, "account_id")
        _str(a, "customer_id")
        _int(a, "balance")
    _ruleset(_need(cfg, "rules"))


def _transfer(ev):
    _customer(ev)
    _str(ev, "account_id")
    _amount(ev)
    _enum(ev, "rail", RAILS)
    _str(ev, "device_id")
    _str(ev, "geo")
    cp = _obj(ev, "counterparty")
    _str(cp, "account_id")
    _str(cp, "bank")
    _str(cp, "name")
    if "first_seen" not in cp:          # the key itself is required, null allowed
        raise Bad("MISSING_FIELD")
    fs = cp["first_seen"]
    if fs is not None:
        if not is_str(fs) or not DATE_RE.match(fs):
            raise Bad("INVALID_FIELD")
        try:
            y, m, d = (int(x) for x in fs.split("-"))
            date(y, m, d)
        except Exception:
            raise Bad("INVALID_FIELD")
    _optional_memo(ev)


def _by_type(ev, t):
    if t == "SESSION_START":
        _session_start(ev)
    elif t == "SESSION_END":
        pass
    elif t == "RULES_UPDATE":
        _ruleset(_need(ev, "rules"))
    elif t == "ANALYST_VERDICT":
        _int(ev, "ref_seq", 1)
        _enum(ev, "verdict", VERDICTS)
    elif t == "BENEFICIARY_ADD":
        _customer(ev)
        b = _obj(ev, "beneficiary")
        _str(b, "account_id")
        _str(b, "bank")
        _str(b, "name")
    elif t == "BILL_PAY":
        _customer(ev)
        _str(ev, "account_id")
        _amount(ev)
        _str(ev, "biller_category")
    elif t == "CARD_TXN":
        _customer(ev)
        _str(ev, "account_id")
        _amount(ev)
        _str(ev, "card_id")
        m = _obj(ev, "merchant")
        _str(m, "id")
        _str(m, "category")
        _str(m, "country")
        _enum(ev, "entry_mode", ENTRY_MODES)
    elif t == "DEVICE_CHANGE":
        _customer(ev)
        _str(ev, "old_device_id")
        _str(ev, "new_device_id")
    elif t == "LOGIN":
        _customer(ev)
        _str(ev, "device_id")
        _str(ev, "geo")
        v = _need(ev, "success")
        if type(v) is not bool:
            raise Bad("INVALID_FIELD")
    elif t == "MFS_CASHOUT":
        _customer(ev)
        _str(ev, "account_id")
        _amount(ev)
        _str(ev, "agent_id")
        _str(ev, "geo")
        _optional_memo(ev)
    elif t == "PASSWORD_RESET":
        _customer(ev)
        _str(ev, "device_id")
        _str(ev, "method")
    elif t == "REMITTANCE_IN":
        _customer(ev)
        _str(ev, "account_id")
        _amount(ev)
        _str(ev, "source_country")
    elif t == "SALARY_CREDIT":
        _customer(ev)
        _str(ev, "account_id")
        _amount(ev)
        _str(ev, "source")
    elif t == "SIM_SWAP":
        _customer(ev)
    elif t == "TRANSFER":
        _transfer(ev)


def validate(ev):
    """Returns an error code, or None when the event is well-formed."""
    if not isinstance(ev, dict):
        return "MALFORMED_JSON"
    try:
        for k in ("session_id", "seq", "type", "ts", "received_at"):
            _need(ev, k)
        if not is_str(ev["session_id"]):
            raise Bad("INVALID_FIELD")
        if not is_int(ev["seq"]) or ev["seq"] < 1:
            raise Bad("INVALID_FIELD")
        t = ev["type"]
        if not is_str(t):
            raise Bad("INVALID_FIELD")
        if t not in EVENT_TYPES:
            raise Bad("UNKNOWN_TYPE")
        _ts(ev, "ts")
        _ts(ev, "received_at")
        if parse_ts(ev["received_at"])[0] < parse_ts(ev["ts"])[0]:
            raise Bad("INVALID_FIELD")
        _by_type(ev, t)
    except Bad as b:
        return b.code
    return None


# Fields that belong to each type (used for duplicate comparison and sanitizing)
TYPE_FIELDS = {
    "ANALYST_VERDICT": ["ref_seq", "verdict"],
    "BENEFICIARY_ADD": ["customer", "beneficiary"],
    "BILL_PAY": ["customer", "account_id", "amount", "biller_category"],
    "CARD_TXN": ["customer", "account_id", "amount", "card_id", "merchant", "entry_mode"],
    "DEVICE_CHANGE": ["customer", "old_device_id", "new_device_id"],
    "LOGIN": ["customer", "device_id", "geo", "success"],
    "MFS_CASHOUT": ["customer", "account_id", "amount", "agent_id", "geo", "memo"],
    "PASSWORD_RESET": ["customer", "device_id", "method"],
    "REMITTANCE_IN": ["customer", "account_id", "amount", "source_country"],
    "RULES_UPDATE": ["rules"],
    "SALARY_CREDIT": ["customer", "account_id", "amount", "source"],
    "SESSION_END": [],
    "SESSION_START": ["config"],
    "SIM_SWAP": ["customer"],
    "TRANSFER": ["customer", "account_id", "amount", "rail", "device_id", "geo",
                 "counterparty", "memo"],
}


def canonical(ev):
    """The part of an event that identifies it: envelope (minus received_at) + its fields."""
    t = ev.get("type")
    keep = {"session_id": ev.get("session_id"), "seq": ev.get("seq"), "type": t, "ts": ev.get("ts")}
    for k in TYPE_FIELDS.get(t, []):
        keep[k] = ev.get(k)
    return keep


def sanitize(ev):
    """Drop fields this document does not list, so rules never read them."""
    t = ev.get("type")
    out = {k: ev[k] for k in ("session_id", "seq", "type", "ts", "received_at") if k in ev}
    for k in TYPE_FIELDS.get(t, []):
        if k in ev:
            out[k] = ev[k]
    return out

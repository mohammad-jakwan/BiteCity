"""Facts a rule can read: event fields, built-in facts and history features.

`MISSING` means "missing or null". Rules treat it as false (except is_missing).
"""
from datetime import date

from .keywords import EVENT_FIELD_SET, FEATURES, MONEY_OUT

MISSING = None  # missing and null are the same thing for rules


def get_path(obj, path):
    """Read a dotted path from a dict. Absent or null -> None."""
    cur = obj
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def key_value(ev, key):
    """The value of a feature key on an event (None if the event has none)."""
    if key == "account":
        return ev.get("account_id")
    if key == "customer":
        c = ev.get("customer")
        return c.get("id") if isinstance(c, dict) else None
    if key == "card":
        return ev.get("card_id")
    if key == "device":
        return ev.get("device_id")
    if key == "payee":
        cp = ev.get("counterparty")
        return cp.get("account_id") if isinstance(cp, dict) else None
    return None


def _is_int(x):
    return type(x) is int


FILTERS = {
    None: lambda ev: True,
    "failed": lambda ev: ev.get("success") is False,
    "succeeded": lambda ev: ev.get("success") is True,
    "big10000": lambda ev: _is_int(ev.get("amount")) and ev["amount"] >= 10000,
    "small100": lambda ev: _is_int(ev.get("amount")) and ev["amount"] <= 100,
    # first_seen missing or null
    "new_payee": lambda ev: get_path(ev, "counterparty.first_seen") is None,
}


def _typed(v):
    """Values of different JSON types are different values."""
    return (type(v).__name__, v)


def compute_feature(name, cur, cur_t, history):
    """history: list of records (dict with 'ev', 't', 'type') processed before cur."""
    spec = FEATURES.get(name)
    if spec is None:
        return MISSING
    kv = key_value(cur, spec["key"])
    if kv is None:
        return MISSING
    types = spec["types"]
    filt = FILTERS[spec["filt"]]
    window = spec["window"]
    lo = cur_t - window * 60 if window is not None else None

    picked = []
    for rec in history:
        if rec["type"] not in types:
            continue
        ev = rec["ev"]
        if key_value(ev, spec["key"]) != kv:
            continue
        if lo is not None and not (lo <= rec["t"] <= cur_t):
            continue
        if not filt(ev):
            continue
        picked.append(rec)

    kind = spec["kind"]
    if kind in ("since", "last"):
        if not picked:
            return MISSING
        latest = picked[-1]  # history is in seq order, ts strictly increasing
        if kind == "since":
            return (cur_t - latest["t"]) // 60
        val = get_path(latest["ev"], spec["field"])
        return val  # None if that event has no value

    evs = [r["ev"] for r in picked]
    if spec["inc"] and cur.get("type") in types and filt(cur):
        evs.append(cur)

    if kind == "count":
        return len(evs)
    if kind == "distinct":
        vals = set()
        for ev in evs:
            v = get_path(ev, spec["field"])
            if v is not None:
                vals.add(_typed(v))
        return len(vals)
    if kind == "sum":
        return sum(ev["amount"] for ev in evs if _is_int(ev.get("amount")))
    if kind == "max":
        amts = [ev["amount"] for ev in evs if _is_int(ev.get("amount"))]
        return max(amts) if amts else MISSING
    return MISSING


def compute_builtin(name, cur, cur_t, cur_date: date, session):
    etype = cur.get("type")
    is_out = etype in MONEY_OUT
    if name == "account.balance":
        if not is_out:
            return MISSING
        return session.balances.get(cur.get("account_id"))
    if name == "txn.hour":
        return session_hour(cur_t) if is_out else MISSING
    if name == "txn.geo_is_home":
        if not is_out:
            return MISSING
        geo = cur.get("geo")
        if geo is None:
            return MISSING
        return geo == get_path(cur, "customer.home_geo")
    if name == "txn.amount_pct_of_monthly_avg":
        if not is_out:
            return MISSING
        amt = cur.get("amount")
        avg = get_path(cur, "customer.avg_monthly_out")
        if not _is_int(amt) or not _is_int(avg):
            return MISSING
        return (amt * 100) // max(1, avg)

    # counterparty.* : transfers only
    if etype != "TRANSFER":
        return MISSING
    cp = cur.get("counterparty") or {}
    if name == "counterparty.is_new":
        return cp.get("first_seen") is None
    if name == "counterparty.first_seen_days":
        fs = cp.get("first_seen")
        if fs is None:
            return MISSING
        try:
            y, m, d = (int(x) for x in fs.split("-"))
            return (cur_date - date(y, m, d)).days
        except Exception:
            return MISSING
    if name == "counterparty.confirmed_fraud":
        return cp.get("account_id") in session.confirmed_fraud
    if name == "counterparty.mins_since_beneficiary_add":
        payee = cp.get("account_id")
        cust = get_path(cur, "customer.id")
        latest = None
        for rec in session.history:
            if rec["type"] != "BENEFICIARY_ADD":
                continue
            ev = rec["ev"]
            if get_path(ev, "customer.id") == cust and get_path(ev, "beneficiary.account_id") == payee:
                latest = rec
        if latest is None:
            return MISSING
        return (cur_t - latest["t"]) // 60
    return MISSING


def session_hour(t):
    # t is seconds since a naive local-time epoch, so the Dhaka hour is direct
    return (t // 3600) % 24


def fact_value(name, cur, cur_t, cur_date, session):
    """Value of any fact keyword for the current event. Unknown names -> MISSING."""
    if name.startswith("event."):
        if name not in EVENT_FIELD_SET:
            return MISSING
        return get_path(cur, name[len("event."):])
    if name in FEATURES:
        return compute_feature(name, cur, cur_t, session.history)
    return compute_builtin(name, cur, cur_t, cur_date, session)

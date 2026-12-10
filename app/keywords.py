"""The keyword table from Night Watch Rule Language section 2, as data.

Everything a rule may read is listed here. Anything else is "missing".
"""

EVENT_TYPES = {
    "ANALYST_VERDICT", "BENEFICIARY_ADD", "BILL_PAY", "CARD_TXN", "DEVICE_CHANGE",
    "LOGIN", "MFS_CASHOUT", "PASSWORD_RESET", "REMITTANCE_IN", "RULES_UPDATE",
    "SALARY_CREDIT", "SESSION_END", "SESSION_START", "SIM_SWAP", "TRANSFER",
}
MONEY_IN = {"SALARY_CREDIT", "REMITTANCE_IN"}
MONEY_OUT = {"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"}
MONEY = MONEY_IN | MONEY_OUT

RAILS = {"NPSB", "BEFTN", "RTGS", "INTERNAL"}
SEGMENTS = {"STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"}
AGE_BANDS = {"18-25", "26-35", "36-45", "46-59", "60+"}
ENTRY_MODES = {"ONLINE", "POS"}
VERDICTS = {"FRAUD", "LEGIT"}
DECISIONS = {"APPROVE", "HOLD", "DECLINE"}
REASONS = {"ACCOUNT_TAKEOVER", "MULE_ACTIVITY", "SOCIAL_ENGINEERING_SCAM",
           "CARD_TESTING", "DORMANT_REACTIVATION", "NONE"}

# event.<path> keywords (read straight from the current event)
EVENT_FIELDS = [
    "event.type", "event.amount", "event.account_id", "event.customer.id",
    "event.customer.segment", "event.customer.age_band", "event.customer.account_age_days",
    "event.customer.last_active_days", "event.customer.avg_monthly_out",
    "event.customer.home_geo", "event.geo", "event.device_id", "event.rail", "event.memo",
    "event.counterparty.account_id", "event.counterparty.bank", "event.counterparty.name",
    "event.counterparty.first_seen", "event.agent_id", "event.card_id", "event.merchant.id",
    "event.merchant.category", "event.merchant.country", "event.entry_mode",
    "event.biller_category", "event.source", "event.source_country", "event.success",
    "event.old_device_id", "event.new_device_id", "event.method",
    "event.beneficiary.account_id", "event.beneficiary.bank", "event.beneficiary.name",
    "event.ref_seq", "event.verdict",
]
EVENT_FIELD_SET = set(EVENT_FIELDS)

BUILTINS = [
    "account.balance", "txn.hour", "txn.geo_is_home", "txn.amount_pct_of_monthly_avg",
    "counterparty.is_new", "counterparty.first_seen_days", "counterparty.confirmed_fraud",
    "counterparty.mins_since_beneficiary_add",
]
BUILTIN_SET = set(BUILTINS)

OUT4 = ("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY")

# Feature specs.
#   kind:   count | distinct | sum | max | since | last
#   types:  event types that count
#   key:    account | customer | card | device | payee   (shared with the current event)
#   window: minutes (both ends included) or None
#   inc:    does the current event also count if it qualifies
#   field:  value read for distinct / last / sum / max
#   filt:   extra filter name (see features.FILTERS)
def _f(kind, types, key, window=None, inc=False, field=None, filt=None):
    return {"kind": kind, "types": tuple(types), "key": key, "window": window,
            "inc": inc, "field": field, "filt": filt}


FEATURES = {
    "f.agents_90m": _f("distinct", ["MFS_CASHOUT"], "account", 90, True, "agent_id"),
    "f.bills_20m": _f("count", ["BILL_PAY"], "account", 20),
    "f.card_30m": _f("count", ["CARD_TXN"], "card", 30),
    "f.card_cnt_5m": _f("count", ["CARD_TXN"], "card", 5),
    "f.card_count_10m": _f("count", ["CARD_TXN"], "card", 10),
    "f.card_max_120m": _f("max", ["CARD_TXN"], "card", 120, True, "amount"),
    "f.card_max_30m": _f("max", ["CARD_TXN"], "card", 30, False, "amount"),
    "f.card_txn_15m": _f("count", ["CARD_TXN"], "card", 15),
    "f.cash_count_60m": _f("count", ["MFS_CASHOUT"], "customer", 60),
    "f.cash_max_45m": _f("max", ["MFS_CASHOUT"], "account", 45, False, "amount"),
    "f.cashouts_10m": _f("count", ["MFS_CASHOUT"], "account", 10),
    "f.cp_senders_30m": _f("distinct", ["TRANSFER"], "payee", 30, True, "account_id"),
    "f.cust_amt_60m": _f("sum", ["TRANSFER", "LOGIN"], "customer", 60, False, "amount"),
    "f.dev_big_60m": _f("count", ["TRANSFER", "MFS_CASHOUT"], "device", 60, False, None, "big10000"),
    "f.dev_fail_30m": _f("count", ["LOGIN"], "device", 30, False, None, "failed"),
    "f.dev_people_60m": _f("distinct", ["LOGIN", "TRANSFER"], "device", 60, False, "customer.id"),
    "f.devices_60m": _f("distinct", ["LOGIN"], "customer", 60, False, "device_id"),
    "f.failed_25m": _f("count", ["LOGIN"], "customer", 25, False, None, "failed"),
    "f.failed_logins_20m": _f("count", ["LOGIN"], "customer", 20, False, None, "failed"),
    "f.failed_logins_30m": _f("count", ["LOGIN"], "customer", 30, False, None, "failed"),
    "f.failed_logins_45m": _f("count", ["LOGIN"], "customer", 45, False, None, "failed"),
    "f.failed_logins_60m": _f("count", ["LOGIN"], "customer", 60, False, None, "failed"),
    "f.last_memo": _f("last", ["TRANSFER"], "account", None, False, "memo"),
    "f.last_out_memo": _f("last", ["TRANSFER", "MFS_CASHOUT"], "account", None, False, "memo"),
    "f.last_reset_method": _f("last", ["PASSWORD_RESET"], "customer", None, False, "method"),
    "f.mins_since_device_change": _f("since", ["DEVICE_CHANGE"], "customer"),
    "f.mins_since_fail": _f("since", ["LOGIN"], "customer", None, False, None, "failed"),
    "f.mins_since_login": _f("since", ["LOGIN"], "customer", None, False, None, "succeeded"),
    "f.mins_since_out": _f("since", OUT4, "account"),
    "f.mins_since_reset": _f("since", ["PASSWORD_RESET"], "customer"),
    "f.mins_since_sim_swap": _f("since", ["SIM_SWAP"], "customer"),
    "f.new_device": _f("last", ["DEVICE_CHANGE"], "customer", None, False, "new_device_id"),
    "f.out_cnt_60m": _f("count", OUT4, "account", 60),
    "f.out_count_10m": _f("count", OUT4, "account", 10),
    "f.out_count_15m": _f("count", OUT4, "account", 15),
    "f.out_count_20m": _f("count", OUT4, "account", 20),
    "f.out_count_25m": _f("count", OUT4, "account", 25),
    "f.out_count_30m": _f("count", OUT4, "account", 30),
    "f.out_new_sum_90m": _f("sum", ["TRANSFER"], "account", 90, False, "amount", "new_payee"),
    "f.out_sum_30m_inc": _f("sum", OUT4, "account", 30, True, "amount"),
    "f.out_sum_15m": _f("sum", OUT4, "account", 15, False, "amount"),
    "f.out_sum_30m": _f("sum", OUT4, "account", 30, False, "amount"),
    "f.out_sum_60m": _f("sum", OUT4, "account", 60, False, "amount"),
    "f.out_sum_90m": _f("sum", OUT4, "account", 90, False, "amount"),
    "f.payers_60m": _f("distinct", ["TRANSFER"], "payee", 60, False, "account_id"),
    "f.senders_15m": _f("distinct", ["TRANSFER"], "payee", 15, True, "account_id"),
    "f.senders_to_cp_60m": _f("distinct", ["TRANSFER"], "payee", 60, True, "account_id"),
    "f.small_card_10m": _f("count", ["CARD_TXN"], "card", 10, False, None, "small100"),
    "f.tr_max_60m": _f("max", ["TRANSFER"], "account", 60, False, "amount"),
}

DEFINED_FACTS = EVENT_FIELD_SET | BUILTIN_SET | set(FEATURES)


def is_defined(fact: str) -> bool:
    return fact in DEFINED_FACTS

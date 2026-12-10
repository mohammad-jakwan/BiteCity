"""Paraphrase tests for the deterministic parser.

    python tests/test_parser.py
Compares by meaning: the compiled condition is evaluated on many random fact assignments.
"""
import itertools
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.parser import parse_rule, strip_private  # noqa: E402
from app.rules import cond_facts, eval_cond  # noqa: E402

L = lambda f, op, v=None: {"fact": f, "op": op, "value": v}  # noqa: E731
ALL = lambda *c: {"all": list(c)}  # noqa: E731
ANY = lambda *c: {"any": list(c)}  # noqa: E731
NOT = lambda c: {"not": c}  # noqa: E731

CASES = [
    # (text, when, decision, reason, freeze, stop)
    ("If the number of different MFS agents who paid out cash-outs (MFS cash-outs) from the same account in the 90 minutes before this event, this one included, is 3 or more, hold it for the analysts as mule activity and keep checking the rest.",
     L("f.agents_90m", "gte", 3), "HOLD", "MULE_ACTIVITY", False, False),
    ("Decline it as card testing when the card has been used for 3 or more card payments of 100 Taka or less in the 10 minutes before this one. Don't check any further rules.",
     L("f.small_card_10m", "gte", 3), "DECLINE", "CARD_TESTING", False, True),
    ("If the number of earlier card payments with the same card in the 5 minutes before this one is at least 4, decline it as card testing, freeze the account, and don't check any further rules.",
     L("f.card_cnt_5m", "gte", 4), "DECLINE", "CARD_TESTING", True, True),
    ("If the largest amount among the earlier card payments with the same card in the 120 minutes before this one, counting this one, is more than 20000, hold it for the analysts as card testing and keep checking the rest.",
     L("f.card_max_120m", "gt", 20000), "HOLD", "CARD_TESTING", False, False),
    ("Approve it with no fraud reason and don't check any further rules if the customer is one of these segments: \"STUDENT\" or \"ELDERLY\".",
     None, "APPROVE", "NONE", False, True),
    ("If the customer's segment is one of STUDENT or ELDERLY, approve it with no fraud reason and don't check any further rules.",
     L("event.customer.segment", "in", ["STUDENT", "ELDERLY"]), "APPROVE", "NONE", False, True),
    ("If the memo contains any of these, ignoring case: \"lottery\", \"prize\", \"বিকাশ\", hold it for the analysts as a social engineering scam, and keep checking the rest.",
     L("event.memo", "contains_any", ["lottery", "prize", "বিকাশ"]), "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("If the merchant's country is none of these: \"BD\", decline it as card testing and keep checking the rest.",
     L("event.merchant.country", "not_in", ["BD"]), "DECLINE", "CARD_TESTING", False, False),
    ("If the customer was last active 365 days ago or more and the amount is 20000 Taka or more, decline it as a dormant reactivation, freeze the account, and don't check any further rules.",
     ALL(L("event.customer.last_active_days", "gte", 365), L("event.amount", "gte", 20000)), "DECLINE", "DORMANT_REACTIVATION", True, True),
    ("If it is not the case that the transfer is made from the customer's home city, and the amount is more than 30000 Taka, hold it for the analysts as an account takeover, and keep checking the rest.",
     ALL(NOT(L("txn.geo_is_home", "eq", True)), L("event.amount", "gt", 30000)), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the memo is missing or null, approve it with no fraud reason and keep checking the rest.",
     L("event.memo", "is_missing"), "APPROVE", "NONE", False, False),
    ("If the sum of the amounts of the outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 60 minutes before this one is 100000 or more, hold it for the analysts as mule activity, and keep checking the rest.",
     L("f.out_sum_60m", "gte", 100000), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the total of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from this account in the 30 minutes before this one, including this one, is at least 80000 Taka, decline it as mule activity and don't check any further rules.",
     L("f.out_sum_30m_inc", "gte", 80000), "DECLINE", "MULE_ACTIVITY", False, True),
    ("If the number of different accounts that sent transfers to the same payee account in the 60 minutes before this one, not counting this one, is 3 or more, hold it for the analysts as mule activity and keep checking the rest.",
     L("f.payers_60m", "gte", 3), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the number of different accounts that sent transfers to the same payee account in the 60 minutes before this one, including this one, is 3 or more, hold it for the analysts as mule activity and keep checking the rest.",
     L("f.senders_to_cp_60m", "gte", 3), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the customer's password was reset 30 minutes ago or less and the method of the latest password reset is \"CALL_CENTER\", decline it as an account takeover, freeze the account and don't check any further rules.",
     ALL(L("f.mins_since_reset", "lte", 30), L("f.last_reset_method", "eq", "CALL_CENTER")), "DECLINE", "ACCOUNT_TAKEOVER", True, True),
    ("Hold it for the analysts as a social engineering scam and keep checking the rest when both the customer is aged 60 or more and the payee is new.",
     ALL(L("event.customer.age_band", "eq", "60+"), L("counterparty.is_new", "eq", True)), "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("If any one of these holds: the amount is 100000 Taka or more, the transfer was sent by RTGS, or the payee has been confirmed as a fraudster, decline it as mule activity and don't check any further rules.",
     ANY(L("event.amount", "gte", 100000), L("event.rail", "eq", "RTGS"), L("counterparty.confirmed_fraud", "eq", True)), "DECLINE", "MULE_ACTIVITY", False, True),
    ("If the customer changed their device 20 minutes ago or less, and the new device of the latest device change is not equal to \"D-1\", hold it for the analysts as an account takeover and keep checking the rest.",
     ALL(L("f.mins_since_device_change", "lte", 20), L("f.new_device", "neq", "D-1")), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If whether the payee is new equals the number 1, decline it as an account takeover and don't check any further rules.",
     L("counterparty.is_new", "eq", 1), "DECLINE", "ACCOUNT_TAKEOVER", False, True),
    ("If the amount is \"7000\" as text... ", None, None, None, None, None),
    ("If the customer's risk score is 80 or more, decline it as an account takeover and don't check any further rules.",
     L("undefined.score", "gte", 80), "DECLINE", "ACCOUNT_TAKEOVER", False, True),
    ("If the number of failed logins of the customer in the 50 minutes before this event is 3 or more, hold it for the analysts as an account takeover and keep checking the rest.",
     L("undefined", "gte", 3), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the payee was added as a beneficiary by this customer 10 minutes ago or less and the amount is 25000 Taka or more, hold it for the analysts as a social engineering scam, and keep checking the rest.",
     ALL(L("counterparty.mins_since_beneficiary_add", "lte", 10), L("event.amount", "gte", 25000)), "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("If the amount is at least 300 percent of the customer's average monthly outgoing amount, hold it for the analysts as a dormant reactivation and keep checking the rest.",
     L("txn.amount_pct_of_monthly_avg", "gte", 300), "HOLD", "DORMANT_REACTIVATION", False, False),
    ("If the amount as a percentage of the customer's average monthly outgoing amount is 300 or more, hold it for the analysts as a dormant reactivation and keep checking the rest.",
     L("txn.amount_pct_of_monthly_avg", "gte", 300), "HOLD", "DORMANT_REACTIVATION", False, False),
    ("If what the customer could still spend from the account is less than 1000, approve it with no fraud reason and keep checking the rest.",
     L("account.balance", "lt", 1000), "APPROVE", "NONE", False, False),
    ("If the hour on a Dhaka clock is one of 0, 1, 2 or 3 and the amount is 10000 or more, hold it for the analysts as an account takeover and keep checking the rest.",
     ALL(L("txn.hour", "in", [0, 1, 2, 3]), L("event.amount", "gte", 10000)), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the number of MFS cash-outs from the same account in the 10 minutes before this one is 2 or more, decline it as mule activity and keep checking the rest.",
     L("f.cashouts_10m", "gte", 2), "DECLINE", "MULE_ACTIVITY", False, False),
    ("If the number of MFS cash-outs by the same customer in the 60 minutes before this one is 3 or more, decline it as mule activity and keep checking the rest.",
     L("f.cash_count_60m", "gte", 3), "DECLINE", "MULE_ACTIVITY", False, False),
    ("If the largest amount among the earlier MFS cash-outs from the same account in the 45 minutes before this one is 20000 or more, hold it for the analysts as mule activity and keep checking the rest.",
     L("f.cash_max_45m", "gte", 20000), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the number of different customers who logged in or made transfers on the same device in the 60 minutes before this one is 2 or more, hold it for the analysts as an account takeover and keep checking the rest.",
     L("f.dev_people_60m", "gte", 2), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the number of different devices the customer logged in from in the 60 minutes before this one is 3 or more, hold it for the analysts as an account takeover and keep checking the rest.",
     L("f.devices_60m", "gte", 3), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the customer failed to log in 3 or more times in the 25 minutes before this one, hold it for the analysts as an account takeover and keep checking the rest.",
     L("f.failed_25m", "gte", 3), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the number of failed logins from the same device in the 30 minutes before this one is 3 or more, hold it for the analysts as an account takeover and keep checking the rest.",
     L("f.dev_fail_30m", "gte", 3), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the same device made 2 or more transfers or MFS cash-outs of at least 10000 Taka in the 60 minutes before this one, hold it for the analysts as mule activity and keep checking the rest.",
     L("f.dev_big_60m", "gte", 2), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the memo of the latest earlier transfer from the same account contains any of these, ignoring case: \"invest\", hold it for the analysts as a social engineering scam and keep checking the rest.",
     L("f.last_memo", "contains_any", ["invest"]), "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("If the memo of the latest earlier transfer or MFS cash-out from the same account is \"Cash\", hold it for the analysts as a social engineering scam and keep checking the rest.",
     L("f.last_out_memo", "eq", "Cash"), "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("If the sum of the amounts of earlier transfers or logins of the same customer in the 60 minutes before this one is 50000 or more, hold it for the analysts as mule activity and keep checking the rest.",
     L("f.cust_amt_60m", "gte", 50000), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the sum of the amounts of earlier transfers from the same account to payees this customer had never paid before, in the 90 minutes before this one, is 40000 or more, hold it for the analysts as a social engineering scam and keep checking the rest.",
     L("f.out_new_sum_90m", "gte", 40000), "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("If the customer's last failed login was 5 minutes ago or less, hold it for the analysts as an account takeover and keep checking the rest.",
     L("f.mins_since_fail", "lte", 5), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the customer's last successful login was more than 120 minutes ago, hold it for the analysts as an account takeover and keep checking the rest.",
     L("f.mins_since_login", "gt", 120), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the number of bill payments from the same account in the 20 minutes before this one is 5 or more, decline it as card testing and keep checking the rest.",
     L("f.bills_20m", "gte", 5), "DECLINE", "CARD_TESTING", False, False),
    ("If the largest amount among the earlier transfers from the same account in the 60 minutes before this one is less than 1000 and the amount is 50000 or more, hold it for the analysts as an account takeover and keep checking the rest.",
     ALL(L("f.tr_max_60m", "lt", 1000), L("event.amount", "gte", 50000)), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If either all of these: the rail is \"INTERNAL\", the amount is 1000 or more, or the account was opened 30 days ago or less, hold it for the analysts as mule activity and keep checking the rest.",
     None, None, None, None, None),
    ("If all of these are true: the customer's account age in days is less than 30, the amount is 20000 or more, and either the payee is new or the transfer is sent by NPSB, decline it as mule activity and don't check any further rules.",
     ALL(L("event.customer.account_age_days", "lt", 30), L("event.amount", "gte", 20000), ANY(L("counterparty.is_new", "eq", True), L("event.rail", "eq", "NPSB"))),
     "DECLINE", "MULE_ACTIVITY", False, True),
    ("If the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 60 minutes before this one is 6 or more, hold it for the analysts as mule activity and keep checking the rest.",
     L("f.out_cnt_60m", "gte", 6), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the customer's days since the payee was first paid, counted on a calendar in Dhaka, is 2 or less, hold it for the analysts as mule activity and keep checking the rest.",
     L("counterparty.first_seen_days", "lte", 2), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the event's entry mode is ONLINE and the merchant's category is \"ELECTRONICS\", hold it for the analysts as card testing and keep checking the rest.",
     ALL(L("event.entry_mode", "eq", "ONLINE"), L("event.merchant.category", "eq", "ELECTRONICS")), "HOLD", "CARD_TESTING", False, False),
    ("If the number of different accounts that sent transfers to the same payee account in the 15 minutes before this one, this one included, is 4 or more, decline it as mule activity and don't check any further rules.",
     L("f.senders_15m", "gte", 4), "DECLINE", "MULE_ACTIVITY", False, True),
    ("If all of an empty list of conditions are met, which is always true, approve it with no fraud reason and keep checking the rest.",
     ALL(), "APPROVE", "NONE", False, False),
    ("If the rail is one of an empty list of values, which is never true, decline it as mule activity and keep checking the rest.",
     L("event.rail", "in", []), "DECLINE", "MULE_ACTIVITY", False, False),
    ("If the customer's SIM was swapped 30 minutes ago or less and the amount is something other than 500, decline it as an account takeover and keep checking the rest.",
     ALL(L("f.mins_since_sim_swap", "lte", 30), L("event.amount", "neq", 500)), "DECLINE", "ACCOUNT_TAKEOVER", False, False),
    ("If the number of earlier card payments with the same card in the 30 minutes before this one is 5 or more, decline it as card testing and keep checking the rest.",
     L("f.card_30m", "gte", 5), "DECLINE", "CARD_TESTING", False, False),
    ("If the number of earlier card payments with the same card in the 15 minutes before this one is 5 or more, decline it as card testing and keep checking the rest.",
     L("f.card_txn_15m", "gte", 5), "DECLINE", "CARD_TESTING", False, False),
    ("If the largest amount among the earlier card payments with the same card in the 30 minutes before this one is 5000 or more, decline it as card testing and keep checking the rest.",
     L("f.card_max_30m", "gte", 5000), "DECLINE", "CARD_TESTING", False, False),
    ("If the number of different accounts that sent transfers to the same payee account in the 30 minutes before this one, including this one, is 3 or more, hold it for the analysts as mule activity and keep checking the rest.",
     L("f.cp_senders_30m", "gte", 3), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the customer's last outgoing payment (a transfer, MFS cash-out, card payment or bill payment) from the same account was 2 minutes ago or less, hold it for the analysts as card testing and keep checking the rest.",
     L("f.mins_since_out", "lte", 2), "HOLD", "CARD_TESTING", False, False),
    ("If the new device of the customer's latest device change is \"D-77\", decline it as an account takeover, freeze the account, and don't check any further rules.",
     L("f.new_device", "eq", "D-77"), "DECLINE", "ACCOUNT_TAKEOVER", True, True),
    ("If the payee's bank is \"Eastern Bank\" and the payee's name contains any of these, ignoring case: \"traders\", hold it for the analysts as mule activity and keep checking the rest.",
     ALL(L("event.counterparty.bank", "eq", "Eastern Bank"), L("event.counterparty.name", "contains_any", ["traders"])), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the customer's home city is \"Dhaka\" and where this event was made is \"Rajshahi\", hold it for the analysts as an account takeover and keep checking the rest.",
     ALL(L("event.customer.home_geo", "eq", "Dhaka"), L("event.geo", "eq", "Rajshahi")), "HOLD", "ACCOUNT_TAKEOVER", False, False),
]


def sample_value(fact, rnd):
    pool = [None, True, False, 0, 1, 2, 3, 4, 5, 10, 30, 60, 99, 100, 101, 500, 999, 1000, 5000, 20000, 25000,
            30000, 50000, 80000, 100000, 300, 365, 22, -5, "STUDENT", "ELDERLY", "RTGS", "NPSB", "INTERNAL",
            "60+", "BD", "IN", "CALL_CENTER", "Cash", "cash", "Dhaka", "Rajshahi", "D-77", "invest bonus",
            "LOTTERY win", "ONLINE", "ELECTRONICS", "Eastern Bank", "Rakib Traders", "বিকাশ পাঠান", "", "7000"]
    return rnd.choice(pool)


def equivalent(a, b, trials=400):
    facts = []
    cond_facts(a, facts)
    cond_facts(b, facts)
    rnd = random.Random(7)
    for _ in range(trials):
        vals = {f: sample_value(f, rnd) for f in facts}
        g = lambda n: vals.get(n)  # noqa: E731
        if eval_cond(a, g) != eval_cond(b, g):
            return False, vals
    return True, None


def main():
    bad = 0
    for text, when, d, r, fz, st in CASES:
        if when is None:
            rule, conf, probs = parse_rule(text)
            print(f"INFO  conf={conf} probs={probs}\n      {json.dumps(strip_private(rule['when']))}\n      {text[:100]}")
            continue
        rule, conf, probs = parse_rule(text)
        w = strip_private(rule["when"])
        ok_out = (rule["then"]["decision"], rule["then"]["reason"], rule["then"]["freeze"], rule["stop"]) == (d, r, fz, st)
        if isinstance(when, dict) and "fact" in when and when["fact"] == "undefined":
            fs = []
            cond_facts(w, fs)
            ok_when = all(f.startswith("undefined") for f in fs)
        else:
            ok_when, ce = equivalent(w, when)
        if ok_out and ok_when:
            print(f"ok    {text[:90]}")
        else:
            bad += 1
            print(f"FAIL  {text}\n      got  {json.dumps(w)} {rule['then']} stop={rule['stop']} conf={conf} {probs}\n      want {json.dumps(when)} {(d, r, fz, st)}")
    print(f"\n{len(CASES) - bad}/{len(CASES)} ok")


main()

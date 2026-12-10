"""Batch 4: one or more desk-style phrasings for every keyword of the table.

    python tests/test_parser_batch4.py
"""
import json
import random
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
src = open(os.path.join(os.path.dirname(__file__), "test_parser.py"), encoding="utf-8").read()
exec(src[:src.index("CASES = [")])
exec(src[src.index('def sample_value'):src.index('def main():')])
from app.parser import parse_rule, strip_private  # noqa: E402

H, D, A = "HOLD", "DECLINE", "APPROVE"
KEEP = "hold it for the analysts as mule activity and keep checking the rest."
C = [
 # ---------------- event fields
 ("If this event is an MFS cash-out and the amount is more than 20000 Taka, " + KEEP,
  ALL(L("event.type", "eq", "MFS_CASHOUT"), L("event.amount", "gt", 20000)), H, "MULE_ACTIVITY", False, False),
 ("If the type of event is one of transfer or MFS cash-out, and the amount is at least 25000 Taka, " + KEEP,
  ALL(L("event.type", "in", ["TRANSFER", "MFS_CASHOUT"]), L("event.amount", "gte", 25000)), H, "MULE_ACTIVITY", False, False),
 ("Approve it with no fraud reason and keep checking the rest if it is not the case that this is a card payment.",
  NOT(L("event.type", "eq", "CARD_TXN")), A, "NONE", False, False),
 ("If the amount is the number 7000, decline it as card testing and keep checking the rest.",
  L("event.amount", "eq", 7000), D, "CARD_TESTING", False, False),
 ("If the customer's own account is one of \"A-201\" or \"A-202\", decline it as mule activity and don't check any further rules.",
  L("event.account_id", "in", ["A-201", "A-202"]), D, "MULE_ACTIVITY", False, True),
 ("If the customer is \"C-777\", decline it as an account takeover, freeze the account, and don't check any further rules.",
  L("event.customer.id", "eq", "C-777"), D, "ACCOUNT_TAKEOVER", True, True),
 ("If the customer is a student and the amount is 15000 or more, hold it for the analysts as a social engineering scam and keep checking the rest.",
  ALL(L("event.customer.segment", "eq", "STUDENT"), L("event.amount", "gte", 15000)), H, "SOCIAL_ENGINEERING_SCAM", False, False),
 ("If the customer's segment is none of these: SALARIED or BUSINESS, and the amount is 100000 or more, " + KEEP,
  ALL(L("event.customer.segment", "not_in", ["SALARIED", "BUSINESS"]), L("event.amount", "gte", 100000)), H, "MULE_ACTIVITY", False, False),
 ("If the customer is aged 18 to 25 and the amount is at least 30000, " + KEEP,
  ALL(L("event.customer.age_band", "eq", "18-25"), L("event.amount", "gte", 30000)), H, "MULE_ACTIVITY", False, False),
 ("If the customer's age band is one of \"46-59\" or \"60+\", hold it for the analysts as a social engineering scam and keep checking the rest.",
  L("event.customer.age_band", "in", ["46-59", "60+"]), H, "SOCIAL_ENGINEERING_SCAM", False, False),
 ("If the account is less than 30 days old and the amount is 10000 or more, " + KEEP,
  ALL(L("event.customer.account_age_days", "lt", 30), L("event.amount", "gte", 10000)), H, "MULE_ACTIVITY", False, False),
 ("If the number of days since the account was opened is 90 or less, " + KEEP,
  L("event.customer.account_age_days", "lte", 90), H, "MULE_ACTIVITY", False, False),
 ("Decline it as a dormant reactivation and freeze the account when the number of days since the customer's last activity before tonight is at least 180. Don't check any further rules.",
  L("event.customer.last_active_days", "gte", 180), D, "DORMANT_REACTIVATION", True, True),
 ("If the customer's average monthly outgoing amount is less than 5000 Taka and the amount is 50000 Taka or more, hold it for the analysts as a dormant reactivation and keep checking the rest.",
  ALL(L("event.customer.avg_monthly_out", "lt", 5000), L("event.amount", "gte", 50000)), H, "DORMANT_REACTIVATION", False, False),
 ("If the customer's usual city or district is \"Sylhet\" and the city or district where this event was made is one of \"Dhaka\" or \"Chattogram\", hold it for the analysts as an account takeover and keep checking the rest.",
  ALL(L("event.customer.home_geo", "eq", "Sylhet"), L("event.geo", "in", ["Dhaka", "Chattogram"])), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the device used is \"D-9\", decline it as an account takeover, freeze the account, and don't check any further rules.",
  L("event.device_id", "eq", "D-9"), D, "ACCOUNT_TAKEOVER", True, True),
 ("If the rail is one of NPSB or BEFTN and the payee is new, " + KEEP,
  ALL(L("event.rail", "in", ["NPSB", "BEFTN"]), L("counterparty.is_new", "eq", True)), H, "MULE_ACTIVITY", False, False),
 ("If it was sent by RTGS and the amount is less than 100000 Taka, " + KEEP,
  ALL(L("event.rail", "eq", "RTGS"), L("event.amount", "lt", 100000)), H, "MULE_ACTIVITY", False, False),
 ("If the memo the customer wrote is \"\", approve it with no fraud reason and keep checking the rest.",
  L("event.memo", "eq", ""), A, "NONE", False, False),
 ("If the payee's account is \"X-771\" or the payee's bank is \"Eastern Bank\"... ", None, None, None, None, None),
 ("If either the payee's account is \"X-771\" or the payee's bank is \"Eastern Bank\", decline it as mule activity and don't check any further rules.",
  ANY(L("event.counterparty.account_id", "eq", "X-771"), L("event.counterparty.bank", "eq", "Eastern Bank")), D, "MULE_ACTIVITY", False, True),
 ("If the payee's name contains any of these, ignoring case: \"traders\", \"enterprise\", hold it for the analysts as mule activity, and keep checking the rest.",
  L("event.counterparty.name", "contains_any", ["traders", "enterprise"]), H, "MULE_ACTIVITY", False, False),
 ("If the date on which this customer first paid this payee is \"2026-12-01\", " + KEEP,
  L("event.counterparty.first_seen", "eq", "2026-12-01"), H, "MULE_ACTIVITY", False, False),
 ("If the MFS agent who paid the cash out is one of \"AG-1\" or \"AG-2\", decline it as mule activity and keep checking the rest.",
  L("event.agent_id", "in", ["AG-1", "AG-2"]), D, "MULE_ACTIVITY", False, False),
 ("If the card used is \"CARD-5\", decline it as card testing, freeze the account, and don't check any further rules.",
  L("event.card_id", "eq", "CARD-5"), D, "CARD_TESTING", True, True),
 ("If the merchant is \"M-88\", decline it as card testing and keep checking the rest.",
  L("event.merchant.id", "eq", "M-88"), D, "CARD_TESTING", False, False),
 ("If what the merchant sells is one of \"CRYPTO\" or \"GIFT_CARDS\" and the merchant's country is something other than \"BD\", hold it for the analysts as card testing and keep checking the rest.",
  ALL(L("event.merchant.category", "in", ["CRYPTO", "GIFT_CARDS"]), L("event.merchant.country", "neq", "BD")), H, "CARD_TESTING", False, False),
 ("If how the card was used is \"ONLINE\", hold it for the analysts as card testing and keep checking the rest.",
  L("event.entry_mode", "eq", "ONLINE"), H, "CARD_TESTING", False, False),
 ("If the kind of bill is \"GAS\" and the amount is 20000 or more, " + KEEP,
  ALL(L("event.biller_category", "eq", "GAS"), L("event.amount", "gte", 20000)), H, "MULE_ACTIVITY", False, False),
 ("If who paid the salary is \"ACME Ltd\", approve it with no fraud reason and keep checking the rest.",
  L("event.source", "eq", "ACME Ltd"), A, "NONE", False, False),
 ("If where the remittance came from is \"AE\", approve it with no fraud reason and keep checking the rest.",
  L("event.source_country", "eq", "AE"), A, "NONE", False, False),
 ("If whether the login worked is false, hold it for the analysts as an account takeover and keep checking the rest.",
  L("event.success", "eq", False), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the device before the change is \"D-1\" and the device after the change is \"D-2\", hold it for the analysts as an account takeover and keep checking the rest.",
  ALL(L("event.old_device_id", "eq", "D-1"), L("event.new_device_id", "eq", "D-2")), H, "ACCOUNT_TAKEOVER", False, False),
 ("If how the password was reset is \"CALL_CENTER\", hold it for the analysts as an account takeover and keep checking the rest.",
  L("event.method", "eq", "CALL_CENTER"), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the saved payee's bank is \"City Bank\" and the saved payee's name is \"Karim\", " + KEEP,
  ALL(L("event.beneficiary.bank", "eq", "City Bank"), L("event.beneficiary.name", "eq", "Karim")), H, "MULE_ACTIVITY", False, False),
 ("If the account saved as a payee is \"X-5\", " + KEEP,
  L("event.beneficiary.account_id", "eq", "X-5"), H, "MULE_ACTIVITY", False, False),
 ("If the seq of the earlier event the verdict is about is 5 and the analysts' verdict is FRAUD, " + KEEP,
  ALL(L("event.ref_seq", "eq", 5), L("event.verdict", "eq", "FRAUD")), H, "MULE_ACTIVITY", False, False),
 # ---------------- built-ins
 ("If what the customer could still spend from this account just before this event is 2000 or less, approve it with no fraud reason and keep checking the rest.",
  L("account.balance", "lte", 2000), A, "NONE", False, False),
 ("If the hour a clock in Dhaka showed is less than 5 and the amount is 20000 or more, hold it for the analysts as an account takeover and keep checking the rest.",
  ALL(L("txn.hour", "lt", 5), L("event.amount", "gte", 20000)), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the event was not made from the customer's home city or district and the amount is 40000 or more, hold it for the analysts as an account takeover and keep checking the rest.",
  ALL(L("txn.geo_is_home", "eq", False), L("event.amount", "gte", 40000)), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the amount is more than 400 percent of the customer's average monthly outgoing amount, hold it for the analysts as a dormant reactivation, and keep checking the rest.",
  L("txn.amount_pct_of_monthly_avg", "gt", 400), H, "DORMANT_REACTIVATION", False, False),
 ("If it's a transfer to a payee this customer has paid before, approve it with no fraud reason and keep checking the rest.",
  L("counterparty.is_new", "eq", False), A, "NONE", False, False),
 ("If this customer first paid this payee 7 days ago or less, " + KEEP,
  L("counterparty.first_seen_days", "lte", 7), H, "MULE_ACTIVITY", False, False),
 ("If the bank's analysts have confirmed this payee as a fraudster, decline it as mule activity, freeze the account, and don't check any further rules.",
  L("counterparty.confirmed_fraud", "eq", True), D, "MULE_ACTIVITY", True, True),
 ("If the customer added this payee as a beneficiary 30 minutes ago or less, and the amount is 20000 or more, hold it for the analysts as a social engineering scam and keep checking the rest.",
  ALL(L("counterparty.mins_since_beneficiary_add", "lte", 30), L("event.amount", "gte", 20000)), H, "SOCIAL_ENGINEERING_SCAM", False, False),
 # ---------------- features
 ("If the number of different agents across this account's MFS cash-outs in the 90 minutes before this event, this one included, is 3 or more, decline it as mule activity and keep checking the rest.",
  L("f.agents_90m", "gte", 3), D, "MULE_ACTIVITY", False, False),
 ("If the account paid 3 or more bills in the 20 minutes before this one, " + KEEP,
  L("f.bills_20m", "gte", 3), H, "MULE_ACTIVITY", False, False),
 ("If this card has been used 6 or more times for card payments in the 30 minutes before this one, decline it as card testing and keep checking the rest.",
  L("f.card_30m", "gte", 6), D, "CARD_TESTING", False, False),
 ("If the same card made 2 or more card payments in the 5 minutes before this one, decline it as card testing and keep checking the rest.",
  L("f.card_cnt_5m", "gte", 2), D, "CARD_TESTING", False, False),
 ("If the number of earlier card payments on the same card in the 10 minutes before this one is more than 3, decline it as card testing and keep checking the rest.",
  L("f.card_count_10m", "gt", 3), D, "CARD_TESTING", False, False),
 ("If the largest amount among the card payments of this card in the 120 minutes before this one, this one included, is less than 200, approve it with no fraud reason and keep checking the rest.",
  L("f.card_max_120m", "lt", 200), A, "NONE", False, False),
 ("If the largest earlier card payment of the same card in the 30 minutes before this one is missing or null and the amount is 30000 or more, hold it for the analysts as card testing and keep checking the rest.",
  ALL(L("f.card_max_30m", "is_missing"), L("event.amount", "gte", 30000)), H, "CARD_TESTING", False, False),
 ("If this card was used for 4 or more card payments in the 15 minutes before this one, decline it as card testing and keep checking the rest.",
  L("f.card_txn_15m", "gte", 4), D, "CARD_TESTING", False, False),
 ("If the customer made 3 or more MFS cash-outs in the 60 minutes before this one, " + KEEP,
  L("f.cash_count_60m", "gte", 3), H, "MULE_ACTIVITY", False, False),
 ("If the biggest earlier MFS cash-out from the same account in the 45 minutes before this one is 15000 or more, " + KEEP,
  L("f.cash_max_45m", "gte", 15000), H, "MULE_ACTIVITY", False, False),
 ("If this account made 2 or more MFS cash-outs in the 10 minutes before this one, " + KEEP,
  L("f.cashouts_10m", "gte", 2), H, "MULE_ACTIVITY", False, False),
 ("If the number of different accounts that sent transfers to this same payee account in the 30 minutes before this one, including this one, is at least 4, decline it as mule activity, and don't check any further rules.",
  L("f.cp_senders_30m", "gte", 4), D, "MULE_ACTIVITY", False, True),
 ("If the sum of the amounts of the customer's earlier transfers or logins in the 60 minutes before this one is more than 80000, " + KEEP,
  L("f.cust_amt_60m", "gt", 80000), H, "MULE_ACTIVITY", False, False),
 ("If the number of earlier transfers or MFS cash-outs from the same device of at least 10000 Taka in the 60 minutes before this one is 3 or more, " + KEEP,
  L("f.dev_big_60m", "gte", 3), H, "MULE_ACTIVITY", False, False),
 ("If this device has had 2 or more failed logins in the 30 minutes before this one, hold it for the analysts as an account takeover and keep checking the rest.",
  L("f.dev_fail_30m", "gte", 2), H, "ACCOUNT_TAKEOVER", False, False),
 ("If 3 or more different customers logged in or made transfers on this same device in the 60 minutes before this one, decline it as an account takeover and keep checking the rest.",
  L("f.dev_people_60m", "gte", 3), D, "ACCOUNT_TAKEOVER", False, False),
 ("If the customer logged in from 3 or more different devices in the 60 minutes before this one, hold it for the analysts as an account takeover and keep checking the rest.",
  L("f.devices_60m", "gte", 3), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the customer had 3 or more failed logins in the 25 minutes before this event, hold it for the analysts as an account takeover and keep checking the rest.",
  L("f.failed_25m", "gte", 3), H, "ACCOUNT_TAKEOVER", False, False),
 ("Hold it for the analysts as an account takeover when both the customer has failed to log in 2 or more times in the 20 minutes before this event and the payee is new. Keep checking the rest.",
  ALL(L("f.failed_logins_20m", "gte", 2), L("counterparty.is_new", "eq", True)), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the customer has failed to log in 5 or more times in the 50 minutes before this event, hold it for the analysts as an account takeover and keep checking the rest.",
  L("undefined", "gte", 5), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the memo of the latest earlier transfer from this account is \"invest bonus\", hold it for the analysts as a social engineering scam and keep checking the rest.",
  L("f.last_memo", "eq", "invest bonus"), H, "SOCIAL_ENGINEERING_SCAM", False, False),
 ("If the memo of the most recent earlier transfer or MFS cash-out from the same account contains any of these, ignoring case: \"prize\", hold it for the analysts as a social engineering scam and keep checking the rest.",
  L("f.last_out_memo", "contains_any", ["prize"]), H, "SOCIAL_ENGINEERING_SCAM", False, False),
 ("If the method of the customer's latest password reset is something other than \"SMS_OTP\", hold it for the analysts as an account takeover and keep checking the rest.",
  L("f.last_reset_method", "neq", "SMS_OTP"), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the customer's latest device change was 15 minutes ago or less, hold it for the analysts as an account takeover and keep checking the rest.",
  L("f.mins_since_device_change", "lte", 15), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the customer's latest failed login was less than 3 minutes ago, hold it for the analysts as an account takeover and keep checking the rest.",
  L("f.mins_since_fail", "lt", 3), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the customer's latest successful login is missing or null, hold it for the analysts as an account takeover and keep checking the rest.",
  L("f.mins_since_login", "is_missing"), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the latest outgoing payment (transfer, MFS cash-out, card payment or bill payment) from this account was 1 minute ago or less, decline it as card testing and keep checking the rest.",
  L("f.mins_since_out", "lte", 1), D, "CARD_TESTING", False, False),
 ("If the customer's password was reset less than 60 minutes ago, hold it for the analysts as an account takeover and keep checking the rest.",
  L("f.mins_since_reset", "lt", 60), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the customer's latest SIM swap was 45 minutes ago or less, hold it for the analysts as an account takeover and keep checking the rest.",
  L("f.mins_since_sim_swap", "lte", 45), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the new device from the customer's latest device change is something other than \"D-1\", hold it for the analysts as an account takeover and keep checking the rest.",
  L("f.new_device", "neq", "D-1"), H, "ACCOUNT_TAKEOVER", False, False),
 ("If this account sent 8 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 60 minutes before this one, " + KEEP,
  L("f.out_cnt_60m", "gte", 8), H, "MULE_ACTIVITY", False, False),
 ("If the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 15 minutes before this one is 3 or more, " + KEEP,
  L("f.out_count_15m", "gte", 3), H, "MULE_ACTIVITY", False, False),
 ("If the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 45 minutes before this one is 3 or more, " + KEEP,
  L("undefined", "gte", 3), H, "MULE_ACTIVITY", False, False),
 ("If the sum of the amounts of this account's earlier transfers to payees it had never paid before, in the 90 minutes before this one, is 50000 or more, hold it for the analysts as a social engineering scam and keep checking the rest.",
  L("f.out_new_sum_90m", "gte", 50000), H, "SOCIAL_ENGINEERING_SCAM", False, False),
 ("If the total of the outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 30 minutes before this one, including this one, is more than 70000, " + KEEP,
  L("f.out_sum_30m_inc", "gt", 70000), H, "MULE_ACTIVITY", False, False),
 ("If the total of the outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 30 minutes before this one is more than 70000, " + KEEP,
  L("f.out_sum_30m", "gt", 70000), H, "MULE_ACTIVITY", False, False),
 ("If the number of different accounts that sent transfers to the same payee account in the 60 minutes before this one, not counting this one, is 2 or more, " + KEEP,
  L("f.payers_60m", "gte", 2), H, "MULE_ACTIVITY", False, False),
 ("If 3 or more different accounts sent transfers to the same payee account in the 15 minutes before this one, this one included, " + KEEP,
  L("f.senders_15m", "gte", 3), H, "MULE_ACTIVITY", False, False),
 ("If the number of different accounts that sent transfers to the same payee account in the 60 minutes before this one, counting this one, is 5 or more, decline it as mule activity, freeze the account, and don't check any further rules.",
  L("f.senders_to_cp_60m", "gte", 5), D, "MULE_ACTIVITY", True, True),
 ("If the number of earlier card payments of 100 Taka or less on the same card in the 10 minutes before this one is at least 3, decline it as card testing and keep checking the rest.",
  L("f.small_card_10m", "gte", 3), D, "CARD_TESTING", False, False),
 ("If the largest earlier transfer from this account in the 60 minutes before this one is less than 1000 Taka and the amount is 30000 Taka or more, hold it for the analysts as an account takeover and keep checking the rest.",
  ALL(L("f.tr_max_60m", "lt", 1000), L("event.amount", "gte", 30000)), H, "ACCOUNT_TAKEOVER", False, False),
 # ---------------- structure
 ("Decline it as an account takeover and freeze the account if any one of these: the customer's SIM was swapped 30 minutes ago or less, the customer's password was reset 30 minutes ago or less, or the customer changed device 30 minutes ago or less. Don't check any further rules.",
  ANY(L("f.mins_since_sim_swap", "lte", 30), L("f.mins_since_reset", "lte", 30), L("f.mins_since_device_change", "lte", 30)), D, "ACCOUNT_TAKEOVER", True, True),
 ("If three things: the payee is new, the amount is 20000 or more, and it is not the case that the transfer was sent by INTERNAL, " + KEEP,
  ALL(L("counterparty.is_new", "eq", True), L("event.amount", "gte", 20000), NOT(L("event.rail", "eq", "INTERNAL"))), H, "MULE_ACTIVITY", False, False),
 ("If either both the customer is aged 60 or more and the payee is new, or the memo contains any of these, ignoring case: \"otp\", hold it for the analysts as a social engineering scam and keep checking the rest.",
  ANY(ALL(L("event.customer.age_band", "eq", "60+"), L("counterparty.is_new", "eq", True)), L("event.memo", "contains_any", ["otp"])), H, "SOCIAL_ENGINEERING_SCAM", False, False),
 ("If whether the payee is new equals the string \"true\", decline it as mule activity and keep checking the rest.",
  L("counterparty.is_new", "eq", "true"), D, "MULE_ACTIVITY", False, False),
 ("If any one of an empty list of conditions is met, which is never true, decline it as mule activity and keep checking the rest.",
  ANY(), D, "MULE_ACTIVITY", False, False),
 ("If the memo contains any of an empty list of values, which is never true, decline it as mule activity and keep checking the rest.",
  L("event.memo", "contains_any", []), D, "MULE_ACTIVITY", False, False),
 ("If the merchant's country is none of an empty list of values, which is always true, approve it with no fraud reason and keep checking the rest.",
  L("event.merchant.country", "not_in", []), A, "NONE", False, False),
]


def _literals(c, out):
    if isinstance(c, dict):
        for k in ("all", "any"):
            for x in c.get(k, []):
                _literals(x, out)
        if "not" in c:
            _literals(c["not"], out)
        v = c.get("value")
        for x in (v if isinstance(v, list) else [v]):
            if x is not None and not isinstance(x, (list, dict)):
                out.append(x)
                if type(x) is int:
                    out.extend([x - 1, x + 1])


def strict_equivalent(a, b, trials=600):
    facts = []
    cond_facts(a, facts)
    cond_facts(b, facts)
    if any(f.startswith("unparsed") for f in facts):
        return False, "unparsed leaf"
    lits = []
    _literals(a, lits)
    _literals(b, lits)
    rnd = random.Random(11)
    for _ in range(trials):
        vals = {}
        for f in facts:
            vals[f] = rnd.choice(lits) if lits and rnd.random() < 0.6 else sample_value(f, rnd)
        g = lambda n: vals.get(n)  # noqa: E731
        if eval_cond(a, g) != eval_cond(b, g):
            return False, vals
    return True, None


def main():
    bad = 0
    for text, when, d, r, fz, st in C:
        rule, conf, probs = parse_rule(text)
        w = strip_private(rule["when"])
        if when is None:
            continue
        ok_out = (rule["then"]["decision"], rule["then"]["reason"], rule["then"]["freeze"], rule["stop"]) == (d, r, fz, st)
        if isinstance(when, dict) and when.get("fact") == "undefined":
            fs = []
            cond_facts(w, fs)
            ok_when = bool(fs) and all(f.startswith("undefined") for f in fs)
        else:
            ok_when, _ = strict_equivalent(w, when)
        if ok_out and ok_when:
            print("ok  ", text[:80])
        else:
            bad += 1
            print("FAIL", text, "\n   got ", json.dumps(w, ensure_ascii=False), rule["then"], rule["stop"], conf, probs,
                  "\n   want", json.dumps(when, ensure_ascii=False), (d, r, fz, st))
    n = len([c for c in C if c[1] is not None])
    print(n - bad, "/", n)


main()

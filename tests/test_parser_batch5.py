"""Batch 5: phrasings that copy the keyword table's own meaning text, plus group wordings.

    python tests/test_parser_batch5.py
"""
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
_here = os.path.dirname(__file__)
src = open(os.path.join(_here, "test_parser.py"), encoding="utf-8").read()
b4 = open(os.path.join(_here, "test_parser_batch4.py"), encoding="utf-8").read()
exec(src[:src.index("CASES = [")])
exec(src[src.index('def sample_value'):src.index('def main():')])
exec(b4[b4.index('def _literals'):b4.rindex('def main():')])
from app.parser import parse_rule, strip_private  # noqa: E402

H, D, A = "HOLD", "DECLINE", "APPROVE"
K = ", hold it for the analysts as an account takeover and keep checking the rest."
M = ", hold it for the analysts as mule activity and keep checking the rest."
C = [
 ("If the number of earlier logins of the same customer whose success equals false, in the 45 minutes before this event (both ends of the window included), is 3 or more" + K,
  L("f.failed_logins_45m", "gte", 3), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the whole minutes, rounded down, from the latest earlier SIM swap of the same customer to this event are 30 or less" + K,
  L("f.mins_since_sim_swap", "lte", 30), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the largest amount among the earlier transfers of the same account, whose time is in the 60 minutes before this event, is 20000 or more" + M,
  L("f.tr_max_60m", "gte", 20000), H, "MULE_ACTIVITY", False, False),
 ("If the number of different devices among the earlier logins of the same customer whose time is in the 60 minutes before this event is 2 or more" + K,
  L("f.devices_60m", "gte", 2), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the number of different customers among the earlier logins or transfers of the same device, in the 60 minutes before this event, is 2 or more" + K,
  L("f.dev_people_60m", "gte", 2), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the sum of the amounts of the earlier transfers of the same account to payees the customer had never paid before, in the 90 minutes before this event, is 50000 or more" + M,
  L("f.out_new_sum_90m", "gte", 50000), H, "MULE_ACTIVITY", False, False),
 ("If the number of earlier card payments of the same card whose amount is at most 100, in the 10 minutes before this event, is 3 or more, decline it as card testing and keep checking the rest.",
  L("f.small_card_10m", "gte", 3), D, "CARD_TESTING", False, False),
 ("If the number of earlier transfers or MFS cash-outs of the same device whose amount is at least 10000, in the 60 minutes before this event, is 2 or more" + M,
  L("f.dev_big_60m", "gte", 2), H, "MULE_ACTIVITY", False, False),
 ("If the memo of the latest earlier transfer of the same account is missing or null, approve it with no fraud reason and keep checking the rest.",
  L("f.last_memo", "is_missing"), A, "NONE", False, False),
 ("If the method of the latest earlier password reset of the same customer is one of \"CALL_CENTER\" or \"BRANCH\"" + K,
  L("f.last_reset_method", "in", ["CALL_CENTER", "BRANCH"]), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the new device of the latest earlier device change of the same customer is missing or null, approve it with no fraud reason and keep checking the rest.",
  L("f.new_device", "is_missing"), A, "NONE", False, False),
 ("If the number of earlier MFS cash-outs of the same customer in the 60 minutes before this event is at least 2" + M,
  L("f.cash_count_60m", "gte", 2), H, "MULE_ACTIVITY", False, False),
 ("If the full minutes that had passed since this customer last added this payee as a beneficiary are 60 or less, hold it for the analysts as a social engineering scam and keep checking the rest.",
  L("counterparty.mins_since_beneficiary_add", "lte", 60), H, "SOCIAL_ENGINEERING_SCAM", False, False),
 ("If how many days ago, counted on a calendar in Dhaka, the customer first paid this payee is less than 3" + M,
  L("counterparty.first_seen_days", "lt", 3), H, "MULE_ACTIVITY", False, False),
 ("If the amount times 100 divided by the customer's average monthly outgoing amount is 300 or more, hold it for the analysts as a dormant reactivation and keep checking the rest.",
  L("txn.amount_pct_of_monthly_avg", "gte", 300), H, "DORMANT_REACTIVATION", False, False),
 ("If the number of different accounts among the earlier transfers to the same payee account in the 30 minutes before this event, the current event included, is 3 or more" + M,
  L("f.cp_senders_30m", "gte", 3), H, "MULE_ACTIVITY", False, False),
 ("If the number of earlier bill payments of the same account in the 20 minutes before this event is 2 or more" + M,
  L("f.bills_20m", "gte", 2), H, "MULE_ACTIVITY", False, False),
 ("If the sum of the amounts of the earlier transfers, MFS cash-outs, card payments or bill payments of the same account in the 15 minutes before this event is 40000 or more" + M,
  L("f.out_sum_15m", "gte", 40000), H, "MULE_ACTIVITY", False, False),
 ("If the number of different agents among the earlier MFS cash-outs of the same account in the 90 minutes before this event, where the current event also counts, is 2 or more" + M,
  L("f.agents_90m", "gte", 2), H, "MULE_ACTIVITY", False, False),
 ("If the largest amount among the earlier MFS cash-outs of the same account in the 45 minutes before this event is missing or null" + M,
  L("f.cash_max_45m", "is_missing"), H, "MULE_ACTIVITY", False, False),
 # outcomes and groups
 ("If the payee is new and the amount is 60000 or more, put it on hold for the analysts as mule activity, but keep checking the rest.",
  ALL(L("counterparty.is_new", "eq", True), L("event.amount", "gte", 60000)), H, "MULE_ACTIVITY", False, False),
 ("If all three of these are true: the payee is new, the amount is 30000 or more and the customer is elderly, hold it for the analysts as a social engineering scam and keep checking the rest.",
  ALL(L("counterparty.is_new", "eq", True), L("event.amount", "gte", 30000), L("event.customer.segment", "eq", "ELDERLY")), H, "SOCIAL_ENGINEERING_SCAM", False, False),
 ("If at least one of these is true: the amount is 90000 or more, the payee has been confirmed as a fraudster, or the transfer was sent by RTGS, decline it as mule activity and don't check any further rules.",
  ANY(L("event.amount", "gte", 90000), L("counterparty.confirmed_fraud", "eq", True), L("event.rail", "eq", "RTGS")), D, "MULE_ACTIVITY", False, True),
 ("If these two things are both true: the customer's SIM was swapped 20 minutes ago or less, and the payee is new, decline it as an account takeover, freeze the account, and don't check any further rules.",
  ALL(L("f.mins_since_sim_swap", "lte", 20), L("counterparty.is_new", "eq", True)), D, "ACCOUNT_TAKEOVER", True, True),
 ("If two things hold: the merchant's country is none of these: \"BD\", and the card has been used for 3 or more card payments in the 10 minutes before this one, decline it as card testing and keep checking the rest.",
  ALL(L("event.merchant.country", "not_in", ["BD"]), L("f.card_count_10m", "gte", 3)), D, "CARD_TESTING", False, False),
 ("When any one of these three things holds: the memo contains any of these, ignoring case: \"gift\", \"lottery\"; the payee is new; or the amount is 50000 or more; hold it for the analysts as a social engineering scam and keep checking the rest.",
  ANY(L("event.memo", "contains_any", ["gift", "lottery"]), L("counterparty.is_new", "eq", True), L("event.amount", "gte", 50000)), H, "SOCIAL_ENGINEERING_SCAM", False, False),
 ("Decline it as an account takeover. This applies when the customer has failed to log in 3 or more times in the 30 minutes before this event and the SIM was swapped 60 minutes ago or less. Freeze the account and don't check any further rules.",
  ALL(L("f.failed_logins_30m", "gte", 3), L("f.mins_since_sim_swap", "lte", 60)), D, "ACCOUNT_TAKEOVER", True, True),
 # edge forms
 ("If the sum of the amounts of the earlier transfers of the same account whose payee's first-seen date is missing or null, in the 90 minutes before this event, is 50000 or more" + K,
  L("f.out_new_sum_90m", "gte", 50000), H, "ACCOUNT_TAKEOVER", False, False),
 ("If it is not the case that any one of these: the payee is new, or the amount is 10000 or more" + K,
  NOT(ANY(L("counterparty.is_new", "eq", True), L("event.amount", "gte", 10000))), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the hour is not equal to 3" + K, L("txn.hour", "neq", 3), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the customer's account age in days is more than -5" + K, L("event.customer.account_age_days", "gt", -5), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the minutes since this customer added this payee as a beneficiary is missing or null" + K,
  L("counterparty.mins_since_beneficiary_add", "is_missing"), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the payee's bank is one of the string \"1\" or the number 1" + K, L("event.counterparty.bank", "in", ["1", 1]), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the entry mode is POS and the amount is less than 50" + K, ALL(L("event.entry_mode", "eq", "POS"), L("event.amount", "lt", 50)), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the merchant's category is not equal to \"GROCERY\" and it is not the case that the merchant's country is \"BD\"" + K,
  ALL(L("event.merchant.category", "neq", "GROCERY"), NOT(L("event.merchant.country", "eq", "BD"))), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the verdict is LEGIT" + K, L("event.verdict", "eq", "LEGIT"), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the customer is one of the business customers and the amount is 500000 or more" + K,
  ALL(L("event.customer.segment", "eq", "BUSINESS"), L("event.amount", "gte", 500000)), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the number of failed logins from this device in the 30 minutes before this one is at least 1, and the customer's last successful login was more than 600 minutes ago" + K,
  ALL(L("f.dev_fail_30m", "gte", 1), L("f.mins_since_login", "gt", 600)), H, "ACCOUNT_TAKEOVER", False, False),
 ("If the customer's latest failed login is missing or null and the customer's latest SIM swap is missing or null, approve it with no fraud reason and don't check any further rules.",
  ALL(L("f.mins_since_fail", "is_missing"), L("f.mins_since_sim_swap", "is_missing")), A, "NONE", False, True),
]


def main():
    bad = 0
    for text, when, d, r, fz, st in C:
        rule, conf, probs = parse_rule(text)
        w = strip_private(rule["when"])
        ok_out = (rule["then"]["decision"], rule["then"]["reason"], rule["then"]["freeze"], rule["stop"]) == (d, r, fz, st)
        ok_when, _ = strict_equivalent(w, when)
        if ok_out and ok_when:
            print("ok  ", text[:80])
        else:
            bad += 1
            print("FAIL", text, "\n   got ", json.dumps(w, ensure_ascii=False), rule["then"], rule["stop"], conf, probs,
                  "\n   want", json.dumps(when, ensure_ascii=False), (d, r, fz, st))
    print(len(C) - bad, "/", len(C))


main()

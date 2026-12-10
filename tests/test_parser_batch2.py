import sys, json
sys.path.insert(0, '.')
sys.argv = ["x"]
exec(open('tests/test_parser.py').read().split("CASES = [")[0])
from app.parser import parse_rule, strip_private
import random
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


CASES2 = [
 ("Hold it for the analysts as mule activity and keep checking the rest when two things come together: the payee account has received transfers from 3 or more different accounts in the 30 minutes before this one, counting this one, and the amount is at least 10000 Taka.",
  ALL(L("f.cp_senders_30m","gte",3), L("event.amount","gte",10000)), "HOLD","MULE_ACTIVITY",False,False),
 ("Decline it as card testing. Do this when the card has already been used for 5 or more card payments in the 10 minutes before this one. Don't check any further rules.",
  L("f.card_count_10m","gte",5), "DECLINE","CARD_TESTING",False,True),
 ("If it's a card payment made online and the merchant's country is none of these: \"BD\", hold it for the analysts as card testing and keep checking the rest.",
  None, None,None,None,None),
 ("If the entry mode is \"ONLINE\" and the merchant's country is none of these: \"BD\", hold it for the analysts as card testing and keep checking the rest.",
  ALL(L("event.entry_mode","eq","ONLINE"), L("event.merchant.country","not_in",["BD"])), "HOLD","CARD_TESTING",False,False),
 ("Approve it with no fraud reason, and don't check any further rules, if the payee was first paid by this customer 365 days ago or more.",
  L("counterparty.first_seen_days","gte",365), "APPROVE","NONE",False,True),
 ("If the account has been inactive for 180 or more days before tonight, and it's an MFS cash-out, decline it as a dormant reactivation, freeze the account, and don't check any further rules.",
  ALL(L("event.customer.last_active_days","gte",180), L("event.type","eq","MFS_CASHOUT")), "DECLINE","DORMANT_REACTIVATION",True,True),
 ("If the customer's age band is \"60+\" and the memo contains any of these, ignoring case: \"otp\", \"pin\", hold it for the analysts as a social engineering scam and keep checking the rest.",
  ALL(L("event.customer.age_band","eq","60+"), L("event.memo","contains_any",["otp","pin"])), "HOLD","SOCIAL_ENGINEERING_SCAM",False,False),
 ("If the customer is aged 60 or more, it is a transfer to a payee they have never paid before, and the amount is 20000 Taka or more, hold it for the analysts as a social engineering scam, and keep checking the rest.",
  ALL(L("event.customer.age_band","eq","60+"), L("counterparty.is_new","eq",True), L("event.amount","gte",20000)), "HOLD","SOCIAL_ENGINEERING_SCAM",False,False),
 ("If it is not the case that either the rail is \"INTERNAL\" or the payee was added as a beneficiary 1440 minutes ago or more, and the amount is 50000 or more, hold it for the analysts as an account takeover and keep checking the rest.",
  ALL(NOT(ANY(L("event.rail","eq","INTERNAL"), L("counterparty.mins_since_beneficiary_add","gte",1440))), L("event.amount","gte",50000)), "HOLD","ACCOUNT_TAKEOVER",False,False),
 ("If the customer's segment is \"EXPAT_FAMILY\", the transfer goes over BEFTN, and the amount is more than 75000, hold it for the analysts as mule activity, and keep checking the rest.",
  ALL(L("event.customer.segment","eq","EXPAT_FAMILY"), L("event.rail","eq","BEFTN"), L("event.amount","gt",75000)), "HOLD","MULE_ACTIVITY",False,False),
 ("If the biller category is \"ELECTRICITY\" and the amount is less than 50, approve it with no fraud reason and don't check any further rules.",
  ALL(L("event.biller_category","eq","ELECTRICITY"), L("event.amount","lt",50)), "APPROVE","NONE",False,True),
 ("If the number of earlier failed logins of this customer in the 20 minutes before this event is at least 3, hold it for the analysts as an account takeover, and keep checking the rest.",
  L("f.failed_logins_20m","gte",3), "HOLD","ACCOUNT_TAKEOVER",False,False),
 ("If the customer has failed to log in 4 or more times in the 60 minutes before this one, decline it as an account takeover, freeze the account, and don't check any further rules.",
  L("f.failed_logins_60m","gte",4), "DECLINE","ACCOUNT_TAKEOVER",True,True),
 ("If the customer has failed to log in 2 or more times in the 30 minutes before this one, hold it for the analysts as an account takeover, and keep checking the rest.",
  L("f.failed_logins_30m","gte",2), "HOLD","ACCOUNT_TAKEOVER",False,False),
 ("If the sum of the amounts of the outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 15 minutes before this one is 30000 or more, hold it for the analysts as mule activity, and keep checking the rest.",
  L("f.out_sum_15m","gte",30000), "HOLD","MULE_ACTIVITY",False,False),
 ("If the sum of the amounts of the outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 90 minutes before this one is 30000 or more, hold it for the analysts as mule activity, and keep checking the rest.",
  L("f.out_sum_90m","gte",30000), "HOLD","MULE_ACTIVITY",False,False),
 ("If the account has sent 2 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 25 minutes before this one, hold it for the analysts as mule activity, and keep checking the rest.",
  L("f.out_count_25m","gte",2), "HOLD","MULE_ACTIVITY",False,False),
 ("If the account has sent 2 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 20 minutes before this one, hold it for the analysts as mule activity, and keep checking the rest.",
  L("f.out_count_20m","gte",2), "HOLD","MULE_ACTIVITY",False,False),
 ("If the account has sent 2 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 15 minutes before this one, hold it for the analysts as mule activity, and keep checking the rest.",
  L("f.out_count_15m","gte",2), "HOLD","MULE_ACTIVITY",False,False),
 ("If the account has sent 2 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 30 minutes before this one, hold it for the analysts as mule activity, and keep checking the rest.",
  L("f.out_count_30m","gte",2), "HOLD","MULE_ACTIVITY",False,False),
 ("If the account has sent 2 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 40 minutes before this one, hold it for the analysts as mule activity, and keep checking the rest.",
  L("undefined","gte",2), "HOLD","MULE_ACTIVITY",False,False),
 ("If the customer's average monthly outgoing amount is 0 and the amount is 5000 or more, hold it for the analysts as a dormant reactivation and keep checking the rest.",
  ALL(L("event.customer.avg_monthly_out","eq",0), L("event.amount","gte",5000)), "HOLD","DORMANT_REACTIVATION",False,False),
 ("If the account was opened less than 7 days ago and the amount is 10000 or more, hold it for the analysts as mule activity and keep checking the rest.",
  ALL(L("event.customer.account_age_days","lt",7), L("event.amount","gte",10000)), "HOLD","MULE_ACTIVITY",False,False),
 ("If the payee has been confirmed as a fraudster by the bank's analysts, decline it as mule activity, freeze the account, and don't check any further rules.",
  L("counterparty.confirmed_fraud","eq",True), "DECLINE","MULE_ACTIVITY",True,True),
 ("If whether the payee was confirmed as a fraudster is true, decline it as mule activity and don't check any further rules.",
  L("counterparty.confirmed_fraud","eq",True), "DECLINE","MULE_ACTIVITY",False,True),
 ("If the event was made in the customer's home city, approve it with no fraud reason and keep checking the rest.",
  L("txn.geo_is_home","eq",True), "APPROVE","NONE",False,False),
 ("If whether the geo is the customer's home is false and the amount is 40000 or more, hold it for the analysts as an account takeover and keep checking the rest.",
  ALL(L("txn.geo_is_home","eq",False), L("event.amount","gte",40000)), "HOLD","ACCOUNT_TAKEOVER",False,False),
 ("If the MFS agent is \"AG-17\", decline it as mule activity and keep checking the rest.",
  L("event.agent_id","eq","AG-17"), "DECLINE","MULE_ACTIVITY",False,False),
 ("If the payee's account is one of \"X-771\", \"X-772\", decline it as mule activity and keep checking the rest.",
  L("event.counterparty.account_id","in",["X-771","X-772"]), "DECLINE","MULE_ACTIVITY",False,False),
 ("If the hour a clock in Dhaka showed when the event happened is 2 or more and the hour is 4 or less, hold it for the analysts as an account takeover and keep checking the rest.",
  ALL(L("txn.hour","gte",2), L("txn.hour","lte",4)), "HOLD","ACCOUNT_TAKEOVER",False,False),
 ("If any one of these: the card's largest earlier card payment in the 30 minutes before this one is missing or null, or the amount is 100 or less, approve it with no fraud reason and keep checking the rest.",
  ANY(L("f.card_max_30m","is_missing"), L("event.amount","lte",100)), "APPROVE","NONE",False,False),
 ("If the memo of the latest earlier transfer from the same account is missing or null, approve it with no fraud reason and keep checking the rest.",
  L("f.last_memo","is_missing"), "APPROVE","NONE",False,False),
 ("If the date this customer first paid this payee is missing or null, hold it for the analysts as mule activity and keep checking the rest.",
  L("event.counterparty.first_seen","is_missing"), "HOLD","MULE_ACTIVITY",False,False),
 ("If the number of different MFS agents among the cash-outs of the same account in the 90 minutes before this event, this one included, is more than 2, decline it as mule activity, freeze the account, and don't check any further rules.",
  L("f.agents_90m","gt",2), "DECLINE","MULE_ACTIVITY",True,True),
 ("If the customer reset their password 15 minutes ago or less, and the latest reset method is \"CALL_CENTER\", and the payee is new, decline it as an account takeover, freeze the account and don't check any further rules.",
  ALL(L("f.mins_since_reset","lte",15), L("f.last_reset_method","eq","CALL_CENTER"), L("counterparty.is_new","eq",True)), "DECLINE","ACCOUNT_TAKEOVER",True,True),
 ("If the customer's latest device change was 30 minutes ago or less and the new device from that change is \"D-x1\", hold it for the analysts as an account takeover and keep checking the rest.",
  ALL(L("f.mins_since_device_change","lte",30), L("f.new_device","eq","D-x1")), "HOLD","ACCOUNT_TAKEOVER",False,False),
 ("If the number of different devices this customer logged in from in the 60 minutes before this one is 2 or more, and the customer's last successful login was 10 minutes ago or less, hold it for the analysts as an account takeover and keep checking the rest.",
  ALL(L("f.devices_60m","gte",2), L("f.mins_since_login","lte",10)), "HOLD","ACCOUNT_TAKEOVER",False,False),
 ("If the amount is the string \"7000\", decline it as card testing and keep checking the rest.",
  L("event.amount","eq","7000"), "DECLINE","CARD_TESTING",False,False),
 ("If the merchant's category is one of \"GIFT_CARDS\" or \"CRYPTO\", and the card was used 2 or more times in the 15 minutes before this one, decline it as card testing and keep checking the rest.",
  ALL(L("event.merchant.category","in",["GIFT_CARDS","CRYPTO"]), L("f.card_txn_15m","gte",2)), "DECLINE","CARD_TESTING",False,False),
]
bad=0
for text, when, d, r, fz, st in CASES2:
    rule, conf, probs = parse_rule(text)
    w = strip_private(rule["when"])
    if when is None:
        print("INFO", json.dumps(w), conf, probs); continue
    ok_out = (rule["then"]["decision"], rule["then"]["reason"], rule["then"]["freeze"], rule["stop"]) == (d, r, fz, st)
    if when.get("fact") == "undefined":
        fs=[]; cond_facts(w, fs); ok_when = all(f.startswith("undefined") for f in fs)
    else:
        ok_when, _ = equivalent(w, when)
    if ok_out and ok_when: print("ok  ", text[:80])
    else:
        bad+=1; print("FAIL", text, "\n   got ", json.dumps(w), rule["then"], rule["stop"], conf, probs, "\n   want", json.dumps(when), (d,r,fz,st))
print(len(CASES2)-bad, "/", len(CASES2))

import sys, json, random
sys.path.insert(0, '.')
src = open('tests/test_parser.py').read()
exec(src[:src.index("CASES = [")])
exec(src[src.index('def sample_value'):src.index('def main():')])
from app.parser import parse_rule, strip_private
C = [
 ("If this card was used for 4 or more card payments in the 10 minutes before this one, decline it as card testing, freeze the account, and don't check any further rules.", L("f.card_count_10m","gte",4), "DECLINE","CARD_TESTING",True,True),
 ("Decline it as card testing when this card was used for 3 or more payments of 100 Taka or less in the 10 minutes before this one. Keep checking the rest.", L("f.small_card_10m","gte",3), "DECLINE","CARD_TESTING",False,False),
 ("If the biggest card payment on this card in the 120 minutes before this one, including this one, is 20000 or more, hold it for the analysts as card testing and keep checking the rest.", L("f.card_max_120m","gte",20000), "HOLD","CARD_TESTING",False,False),
 ("If more than 2 different agents paid out MFS cash-outs from this account in the 90 minutes before this one, including this one, decline it as mule activity and don't check any further rules.", L("f.agents_90m","gt",2), "DECLINE","MULE_ACTIVITY",False,True),
 ("If 3 or more different accounts sent transfers to this payee in the 15 minutes before this one, including this one, hold it for the analysts as mule activity and keep checking the rest.", L("f.senders_15m","gte",3), "HOLD","MULE_ACTIVITY",False,False),
 ("If the total amount of this customer's transfers or logins in the 60 minutes before this one is 50000 or more, hold it for the analysts as mule activity and keep checking the rest.", L("f.cust_amt_60m","gte",50000), "HOLD","MULE_ACTIVITY",False,False),
 ("If at least 2 transfers or MFS cash-outs of 10000 Taka or more were made from the same device in the 60 minutes before this one, hold it for the analysts as mule activity and keep checking the rest.", L("f.dev_big_60m","gte",2), "HOLD","MULE_ACTIVITY",False,False),
 ("If the number of failed logins in the 30 minutes before this one is 2 or more, hold it for the analysts as an account takeover and keep checking the rest.", L("f.failed_logins_30m","gte",2), "HOLD","ACCOUNT_TAKEOVER",False,False),
 ("Hold it for the analysts as an account takeover, and keep checking the rest, if all of these: the customer's SIM was swapped 120 minutes ago or less, the customer changed device 120 minutes ago or less, and the amount is 10000 or more.", ALL(L("f.mins_since_sim_swap","lte",120), L("f.mins_since_device_change","lte",120), L("event.amount","gte",10000)), "HOLD","ACCOUNT_TAKEOVER",False,False),
 ("If either both the payee is new and the amount is 30000 or more, or the payee has been confirmed as a fraudster, decline it as mule activity and don't check any further rules.", ANY(ALL(L("counterparty.is_new","eq",True), L("event.amount","gte",30000)), L("counterparty.confirmed_fraud","eq",True)), "DECLINE","MULE_ACTIVITY",False,True),
 ("If it is not the case that both the payee is new and the memo is missing or null, approve it with no fraud reason and keep checking the rest.", NOT(ALL(L("counterparty.is_new","eq",True), L("event.memo","is_missing"))), "APPROVE","NONE",False,False),
 ("If the memo contains any of these, ignoring case: \"ঋণ\", \"loan\", \"help\", and the customer is aged 60 or more, hold it for the analysts as a social engineering scam and keep checking the rest.", ALL(L("event.memo","contains_any",["ঋণ","loan","help"]), L("event.customer.age_band","eq","60+")), "HOLD","SOCIAL_ENGINEERING_SCAM",False,False),
 ("If the customer's segment is something other than \"BUSINESS\" and the amount is 200000 or more, hold it for the analysts as mule activity and keep checking the rest.", ALL(L("event.customer.segment","neq","BUSINESS"), L("event.amount","gte",200000)), "HOLD","MULE_ACTIVITY",False,False),
 ("If the customer had been inactive for 365 days or more before tonight, decline it as a dormant reactivation, freeze the account, and don't check any further rules.", L("event.customer.last_active_days","gte",365), "DECLINE","DORMANT_REACTIVATION",True,True),
 ("If the number of days since the customer's last activity before tonight is 200 or more and the customer's last successful login was 30 minutes ago or less, hold it for the analysts as a dormant reactivation and keep checking the rest.", ALL(L("event.customer.last_active_days","gte",200), L("f.mins_since_login","lte",30)), "HOLD","DORMANT_REACTIVATION",False,False),
 ("If the sum of the amounts of earlier transfers from this account to payees it had never paid before in the 90 minutes before this one is more than 60000, decline it as a social engineering scam and keep checking the rest.", L("f.out_new_sum_90m","gt",60000), "DECLINE","SOCIAL_ENGINEERING_SCAM",False,False),
 ("If the number of MFS cash-outs from the same account in the 10 minutes before this one is 0, approve it with no fraud reason and keep checking the rest.", L("f.cashouts_10m","eq",0), "APPROVE","NONE",False,False),
 ("If the number of different customers who used the same device for logins or transfers in the 60 minutes before this one is 3 or more, decline it as an account takeover and keep checking the rest.", L("f.dev_people_60m","gte",3), "DECLINE","ACCOUNT_TAKEOVER",False,False),
 ("If the largest transfer from the same account in the 60 minutes before this one is 5000 or less and the amount is 40000 or more, hold it for the analysts as an account takeover and keep checking the rest.", ALL(L("f.tr_max_60m","lte",5000), L("event.amount","gte",40000)), "HOLD","ACCOUNT_TAKEOVER",False,False),
 ("If the transfer is sent by RTGS and it is not the case that the payee was first paid 30 days ago or more, hold it for the analysts as mule activity and keep checking the rest.", ALL(L("event.rail","eq","RTGS"), NOT(L("counterparty.first_seen_days","gte",30))), "HOLD","MULE_ACTIVITY",False,False),
 ("If the amount is 50000 or more and either the customer is elderly or the customer's age band is \"18-25\", hold it for the analysts as a social engineering scam and keep checking the rest.", ALL(L("event.amount","gte",50000), ANY(L("event.customer.segment","eq","ELDERLY"), L("event.customer.age_band","eq","18-25"))), "HOLD","SOCIAL_ENGINEERING_SCAM",False,False),
 ("Approve it with no fraud reason and don't check any further rules when the payee was added as a beneficiary by this customer more than 10080 minutes ago.", L("counterparty.mins_since_beneficiary_add","gt",10080), "APPROVE","NONE",False,True),
]
bad = 0
for text, when, d, r, fz, st in C:
    rule, conf, probs = parse_rule(text)
    w = strip_private(rule["when"])
    ok_out = (rule["then"]["decision"], rule["then"]["reason"], rule["then"]["freeze"], rule["stop"]) == (d, r, fz, st)
    ok_when, _ = equivalent(w, when)
    if ok_out and ok_when: print("ok  ", text[:80])
    else:
        bad += 1; print("FAIL", text, "\n   got ", json.dumps(w), rule["then"], rule["stop"], conf, probs, "\n   want", json.dumps(when), (d, r, fz, st))
print(len(C) - bad, "/", len(C))

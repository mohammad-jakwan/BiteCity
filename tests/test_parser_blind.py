import json
import random
import sys

import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app.parser import parse_rule, strip_private  # noqa: E402
from app.rules import eval_cond, cond_facts  # noqa: E402

EVENT_FIELDS = """type amount account_id customer.id customer.segment customer.age_band customer.account_age_days
customer.last_active_days customer.avg_monthly_out customer.home_geo geo device_id rail memo counterparty.account_id
counterparty.bank counterparty.name counterparty.first_seen agent_id card_id merchant.id merchant.category
merchant.country entry_mode biller_category source source_country success old_device_id new_device_id method
beneficiary.account_id beneficiary.bank beneficiary.name ref_seq verdict""".split()
BUILTINS = """account.balance txn.hour txn.geo_is_home txn.amount_pct_of_monthly_avg counterparty.is_new
counterparty.first_seen_days counterparty.confirmed_fraud counterparty.mins_since_beneficiary_add""".split()
FEATS = """agents_90m bills_20m card_30m card_cnt_5m card_count_10m card_max_120m card_max_30m card_txn_15m
cash_count_60m cash_max_45m cashouts_10m cp_senders_30m cust_amt_60m dev_big_60m dev_fail_30m dev_people_60m
devices_60m failed_25m failed_logins_20m failed_logins_30m failed_logins_45m failed_logins_60m last_memo
last_out_memo last_reset_method mins_since_device_change mins_since_fail mins_since_login mins_since_out
mins_since_reset mins_since_sim_swap new_device out_cnt_60m out_count_10m out_count_15m out_count_20m
out_count_25m out_count_30m out_new_sum_90m out_sum_30m_inc out_sum_15m out_sum_30m out_sum_60m out_sum_90m
payers_60m senders_15m senders_to_cp_60m small_card_10m tr_max_60m""".split()
TABLE = set("event." + x for x in EVENT_FIELDS) | set(BUILTINS) | set("f." + x for x in FEATS)
assert len(TABLE) == 93, len(TABLE)


def literals(c, out):
    if not isinstance(c, dict):
        return
    for k in ("all", "any"):
        for x in c.get(k, []) or []:
            literals(x, out)
    if "not" in c:
        literals(c["not"], out)
    v = c.get("value")
    for x in (v if isinstance(v, list) else [v]):
        if x is None or isinstance(x, (list, dict)):
            continue
        out.append(x)
        if type(x) is int:
            out += [x - 1, x + 1, str(x)]
        if type(x) is str:
            out += [x.upper(), x.lower(), "zz" + x + "q", "ZZ" + x.upper() + "Q", x + " ", ""]
            try:
                out.append(int(x))
            except ValueError:
                pass


def pool(lits):
    base = [None, True, False, 0, 1, -1, 7, 100, 10 ** 12, "", "x", "BD", "Dhaka", "1", "true", "false"]
    return list(lits) + base


def equivalent(exp, got, trials=3000):
    ef, gf = [], []
    cond_facts(exp, ef)
    cond_facts(got, gf)
    exp_undef = any(f not in TABLE for f in ef)
    for f in gf:
        if f not in TABLE and (f.startswith("unparsed") or f.startswith("undefined")) and not exp_undef:
            return False, "parser emitted %s for a defined meaning" % f
    facts = list(dict.fromkeys(ef + gf))
    live = [f for f in facts if f in TABLE]
    lits = []
    literals(exp, lits)
    literals(got, lits)
    vals_pool = pool(lits)
    rnd = random.Random(7)

    def check(vals):
        g = lambda n: vals.get(n) if n in TABLE else None  # noqa: E731
        return eval_cond(exp, g) == eval_cond(got, g)

    # systematic single-fact sweeps + random joint assignments
    for _ in range(trials):
        vals = {f: rnd.choice(vals_pool) for f in live}
        if not check(vals):
            return False, vals
    for f in live:
        for v in vals_pool:
            for _ in range(8):
                vals = {h: rnd.choice(vals_pool) for h in live}
                vals[f] = v
                if not check(vals):
                    return False, vals
    return True, None


def norm_then(t):
    t = t or {}
    return {"decision": t.get("decision"), "reason": t.get("reason"), "freeze": bool(t.get("freeze", False))}


def main():
    cases = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "blind_cases.json"), encoding="utf-8"))
    fails = []
    for c in cases:
        exp = c["expected"]
        try:
            rule, confident, problems = parse_rule(c["text"])
            got_when = strip_private(rule["when"])
            got = {"when": got_when, "then": rule.get("then"), "stop": rule.get("stop")}
        except Exception as e:  # noqa: BLE001
            fails.append({"id": c["id"], "text": c["text"], "expected": exp, "got": "EXCEPTION %r" % e, "why": "exception"})
            continue
        why = []
        ok, info = equivalent(exp["when"], got_when)
        if not ok:
            why.append("condition differs: %s" % (info if isinstance(info, str) else "counterexample " + json.dumps(info, ensure_ascii=False)))
        if norm_then(got["then"]) != exp["then"]:
            why.append("then differs")
        if got["stop"] is not exp["stop"]:
            why.append("stop differs")
        if why:
            fails.append({"id": c["id"], "text": c["text"], "expected": exp, "got": got, "confident": confident,
                          "problems": problems, "why": "; ".join(why)})
    print("PASS %d / %d" % (len(cases) - len(fails), len(cases)))
    pass  # failures are printed above
    for f in fails:
        print("=" * 100)
        print(f["id"], f["text"])
        print("EXP", json.dumps(f["expected"], ensure_ascii=False, separators=(",", ":")))
        print("GOT", json.dumps(f["got"], ensure_ascii=False, separators=(",", ":")))
        print("WHY", f["why"], "| confident:", f.get("confident"), "| problems:", f.get("problems"))


if __name__ == "__main__":
    main()

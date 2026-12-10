"""Evaluate compiled rules (Rule Language sections 1.2 - 1.4)."""
import unicodedata

from .keywords import BUILTIN_SET, FEATURES

SEVERITY = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}


def _jtype(v):
    """JSON type name. Booleans are not numbers."""
    if type(v) is bool:
        return "bool"
    if type(v) is int:
        return "int"
    if type(v) is float:
        return "int" if v == int(v) else "float"
    if type(v) is str:
        return "str"
    if v is None:
        return "null"
    if isinstance(v, list):
        return "list"
    if isinstance(v, dict):
        return "dict"
    return "other"


def _same(a, b):
    ta, tb = _jtype(a), _jtype(b)
    return ta == tb and ta in ("bool", "int", "str") and a == b


def _norm(s):
    return unicodedata.normalize("NFC", s).lower()


def eval_leaf(fv, op, val):
    if op == "is_missing":
        return fv is None
    if fv is None:
        return False
    tf = _jtype(fv)
    if op in ("eq", "neq"):
        if _jtype(val) != tf or tf not in ("bool", "int", "str"):
            return False
        return (fv == val) if op == "eq" else (fv != val)
    if op in ("gt", "gte", "lt", "lte"):
        if tf != "int" or _jtype(val) != "int":
            return False
        if op == "gt":
            return fv > val
        if op == "gte":
            return fv >= val
        if op == "lt":
            return fv < val
        return fv <= val
    if op in ("in", "not_in"):
        if not isinstance(val, list):
            return False
        hit = any(_same(e, fv) for e in val)
        return hit if op == "in" else not hit
    if op == "contains_any":
        if tf != "str" or not isinstance(val, list):
            return False
        nf = _norm(fv)
        for e in val:
            if type(e) is str and _norm(e) in nf:
                return True
        return False
    return False  # unknown operator


def eval_cond(cond, get):
    """get(fact_name) -> value or None."""
    if not isinstance(cond, dict):
        return False
    if "all" in cond:
        return all(eval_cond(c, get) for c in cond["all"])
    if "any" in cond:
        return any(eval_cond(c, get) for c in cond["any"])
    if "not" in cond:
        return not eval_cond(cond["not"], get)
    if "fact" in cond:
        return eval_leaf(get(cond["fact"]), cond.get("op"), cond.get("value"))
    return False


def cond_facts(cond, out):
    """Collect fact names a condition reads, in reading order."""
    if not isinstance(cond, dict):
        return
    for k in ("all", "any"):
        if k in cond:
            for c in cond[k]:
                cond_facts(c, out)
            return
    if "not" in cond:
        cond_facts(cond["not"], out)
        return
    f = cond.get("fact")
    if isinstance(f, str) and f not in out:
        out.append(f)


def ordered_rules(compiled_ruleset):
    """Enabled rules, lower priority first, ties by id (code-point order)."""
    rules = [r for r in compiled_ruleset["rules"] if r.get("enabled", True)]
    rules.sort(key=lambda r: (r["priority"], r["id"]))
    return rules


def graded_fact_names(compiled_ruleset):
    """Built-ins and features read by any enabled rule (event.* not echoed)."""
    names = []
    for r in ordered_rules(compiled_ruleset):
        cond_facts(r.get("when"), names)
    return [n for n in names if n in BUILTIN_SET or n in FEATURES]


def run_rules(compiled_ruleset, get):
    """Returns (decision, reason_codes, matched_rules, freeze_flag)."""
    matched = []
    for r in ordered_rules(compiled_ruleset):
        if eval_cond(r.get("when"), get):
            matched.append(r)
            if r.get("stop"):
                break
    if not matched:
        d = compiled_ruleset.get("default") or {}
        return d.get("decision", "APPROVE"), [d.get("reason", "NONE")], [], False

    # Organizers' clarification (10 Dec): the strictest matched decision wins, DECLINE > HOLD > APPROVE,
    # and reason_codes come only from the matched rules whose decision IS that winning decision
    # (in evaluation order, each once; NONE only when there is nothing else to report).
    decision = max((r["then"]["decision"] for r in matched), key=lambda d: SEVERITY[d])
    reasons = []
    for r in matched:
        if r["then"]["decision"] != decision:
            continue
        rc = r["then"].get("reason", "NONE")
        if rc != "NONE" and rc not in reasons:
            reasons.append(rc)
    if not reasons:
        reasons = ["NONE"]
    freeze = decision == "DECLINE" and any(
        r["then"]["decision"] == "DECLINE" and r["then"].get("freeze") for r in matched)
    return decision, reasons, [r["id"] for r in matched], freeze

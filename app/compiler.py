"""Turns a ruleset (English texts) into compiled rules.

1. The deterministic parser translates every rule instantly.
2. A rule the parser is not sure about is sent to Gemini (if a key is set).
3. Results are cached by text, so a repeated ruleset never costs another call.

The service always answers ACK to SESSION_START / RULES_UPDATE (a 422 is never the
expected answer); a rule nobody could translate keeps its best-effort form.
"""
import asyncio
import logging

from . import llm
from .parser import parse_rule, strip_private

log = logging.getLogger("nightwatch.compiler")

CACHE = {}           # text -> compiled rule (when/then/stop), trusted
LLM_INFLIGHT = {}    # text -> asyncio.Task


class Holder:
    """provisional: usable right away. final: future with the best ruleset."""

    def __init__(self, provisional, final):
        self.provisional = provisional
        self.final = final
        self.timed_out = False


def _default(rs):
    d = rs.get("default") or {}
    return {"decision": d.get("decision", "APPROVE"), "reason": d.get("reason", "NONE")}


def compile_text(text):
    """Parser only. Returns (rule, confident, problems)."""
    if text in CACHE:
        return CACHE[text], True, []
    rule, confident, problems = parse_rule(text or "")
    rule = {"when": strip_private(rule["when"]), "then": rule["then"], "stop": rule["stop"]}
    if confident:
        CACHE[text] = rule
    return rule, confident, problems


async def _llm_once(text):
    task = LLM_INFLIGHT.get(text)
    if task is None:
        task = asyncio.ensure_future(llm.translate(text))
        LLM_INFLIGHT[text] = task
    try:
        res = await task
    finally:
        if task.done():
            LLM_INFLIGHT.pop(text, None)
    if res is not None:
        CACHE[text] = res
    return res


def start_compile(rs):
    loop = asyncio.get_running_loop()
    rules = []
    unsure = []   # (index, text)
    for r in rs.get("rules") or []:
        base = {"id": r.get("id"), "priority": r.get("priority", 0), "enabled": r.get("enabled", True) is not False}
        if "when" in r and "then" in r:            # already compiled (used by tests)
            rules.append({**base, "when": r["when"], "then": r["then"], "stop": bool(r.get("stop"))})
            continue
        if not base["enabled"]:
            rules.append({**base, "when": {"any": []}, "then": {"decision": "APPROVE", "reason": "NONE"},
                          "stop": False})
            continue
        text = r.get("text") or ""
        try:
            rule, confident, problems = compile_text(text)
        except Exception as e:  # parser bug: keep the night alive
            log.exception("parser crashed on %r", text)
            rule, confident, problems = ({"when": {"any": []}, "then": {"decision": "APPROVE", "reason": "NONE",
                                                                        "freeze": False}, "stop": False},
                                         False, [repr(e)])
        if not confident:
            log.warning("parser unsure about %s: %s | %s", base["id"], problems, text)
            unsure.append((len(rules), text))
        rules.append({**base, **rule})
    provisional = {"version": rs.get("version"), "default": _default(rs), "rules": rules}

    if not unsure or not llm.enabled():
        fut = loop.create_future()
        fut.set_result(provisional)
        return Holder(provisional, fut)

    async def refine():
        results = await asyncio.gather(*(_llm_once(t) for _, t in unsure), return_exceptions=True)
        final_rules = list(rules)
        for (idx, text), res in zip(unsure, results):
            if isinstance(res, dict):
                final_rules[idx] = {**final_rules[idx], **res}
                log.info("gemini translated %s", final_rules[idx]["id"])
        return {"version": rs.get("version"), "default": _default(rs), "rules": final_rules}

    return Holder(provisional, asyncio.ensure_future(refine()))

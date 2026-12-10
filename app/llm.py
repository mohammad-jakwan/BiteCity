"""Gemini fallback: used only for a rule text the deterministic parser is not sure about.

Configure with environment variables:
  GEMINI_API_KEY   your Google AI Studio key (never commit it)
  GEMINI_MODEL     e.g. gemini-4-hydrogen (default gemini-2.5-flash, falls back to gemini-flash-latest)
  LLM_TIMEOUT_S    default 12
"""
import json
import logging
import os
import re
from pathlib import Path

import httpx

from .keywords import DECISIONS, REASONS

log = logging.getLogger("nightwatch.llm")

HERE = Path(__file__).parent
LANG = (HERE / "prompt_language.txt").read_text(encoding="utf-8")
TABLE = (HERE / "prompt_keywords.txt").read_text(encoding="utf-8")

OPS = {"eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing"}

PROMPT = """You translate one fraud rule, spoken in English by a bank's risk desk, into an exact JSON rule.

=== THE RULE LANGUAGE (authoritative) ===
{lang}

=== THE KEYWORD TABLE (authoritative) ===
{table}

=== YOUR TASK ===
Translate this rule text:
<<<{text}>>>

Return ONLY a JSON object of this shape, nothing else:
{{"when": <condition>, "then": {{"decision": "APPROVE"|"HOLD"|"DECLINE", "reason": "<REASON>", "freeze": true|false}}, "stop": true|false}}
where <condition> is {{"fact": "<keyword>", "op": "<operator>", "value": <value>}} or {{"all": [...]}} or {{"any": [...]}} or {{"not": <condition>}}.
Rules:
- Use keywords exactly as in the table (event.*, built-in facts, f.* features). If the text mentions something the table does not define
  (for example a score, or a window the table does not list such as f.out_count_50m), still write a keyword for it named the way the
  table would name it; it will read as missing.
- Numbers are integers. Quoted text values are strings, exactly as written. Booleans are true/false.
- "X or more"/"at least X" -> gte; "X or less"/"no more than X" -> lte; "more than X" -> gt; "less than X" -> lt.
- "is missing or null" -> is_missing with value null. "is one of" -> in, "is none of" -> not_in,
  "contains any of these, ignoring case" -> contains_any. "is not equal to"/"something other than" -> neq.
- "it is not the case that ..." -> not. Enum values said in words map to the enum (e.g. "aged 60 or more" -> event.customer.age_band eq "60+").
- Add nothing the text does not say. freeze is true only if the text says to freeze the account.
"""


def enabled():
    return bool(os.environ.get("GEMINI_API_KEY"))


def _valid_cond(c, depth=0):
    if depth > 12 or not isinstance(c, dict):
        return False
    if "all" in c or "any" in c:
        k = "all" if "all" in c else "any"
        return isinstance(c[k], list) and all(_valid_cond(x, depth + 1) for x in c[k])
    if "not" in c:
        return _valid_cond(c["not"], depth + 1)
    if isinstance(c.get("fact"), str) and c.get("op") in OPS:
        return True
    return False


def _clean_cond(c):
    if "all" in c:
        return {"all": [_clean_cond(x) for x in c["all"]]}
    if "any" in c:
        return {"any": [_clean_cond(x) for x in c["any"]]}
    if "not" in c:
        return {"not": _clean_cond(c["not"])}
    v = c.get("value")
    if isinstance(v, float) and v == int(v):
        v = int(v)
    return {"fact": c["fact"].strip(), "op": c["op"], "value": v}


def validate_rule(obj):
    if not isinstance(obj, dict):
        return None
    when, then = obj.get("when"), obj.get("then")
    if not _valid_cond(when) or not isinstance(then, dict):
        return None
    d, r = then.get("decision"), then.get("reason", "NONE")
    if d not in DECISIONS or r not in REASONS:
        return None
    freeze = bool(then.get("freeze")) and d == "DECLINE"
    return {"when": _clean_cond(when), "then": {"decision": d, "reason": r, "freeze": freeze},
            "stop": bool(obj.get("stop"))}


async def translate(text):
    """Returns a compiled rule dict or None."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return None
    first = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    models = [first] + [m for m in ("gemini-flash-latest",) if m != first]
    timeout = float(os.environ.get("LLM_TIMEOUT_S", "12"))
    prompt = PROMPT.format(lang=LANG, table=TABLE, text=text)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            for model in models:
                body = {
                    "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
                }
                if "2.5" in model:
                    body["generationConfig"]["thinkingConfig"] = {"thinkingBudget": 1024}
                else:
                    body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": "low"}
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                resp = await client.post(url, params={"key": key}, json=body)
                if resp.status_code == 400 and "thinking" in resp.text.lower():
                    body["generationConfig"].pop("thinkingConfig", None)   # model has no such knob
                    resp = await client.post(url, params={"key": key}, json=body)
                if resp.status_code == 404:          # model retired -> try the newest Flash
                    log.warning("gemini model %s not found, trying next", model)
                    continue
                if resp.status_code != 200:
                    log.warning("gemini status %s: %s", resp.status_code, resp.text[:300])
                    return None
                data = resp.json()
                parts = data["candidates"][0]["content"]["parts"]
                out = "".join(p.get("text", "") for p in parts)
                m = re.search(r"\{.*\}", out, re.S)
                if not m:
                    return None
                rule = validate_rule(json.loads(m.group(0)))
                if rule is None:
                    log.warning("gemini returned an invalid rule: %s", out[:300])
                return rule
    except Exception as e:
        log.warning("gemini call failed: %r", e)
    return None

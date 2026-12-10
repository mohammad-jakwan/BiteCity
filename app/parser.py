"""Deterministic translator: the desk's spoken English -> an exact compiled rule.

It follows the conventions of Rule Language section 1.7:
  outcome words   approve / hold / decline, "as a <reason>", "with no fraud reason",
                  "freeze the account", "don't check any further rules" / "keep checking the rest"
  boundaries      X or more | at least X | X or less | no more than X | more than X | less than X
  lists           is one of ... | is none of ... | contains any of these, ignoring case: ...
  grouping        both .. and .. | either .. or .. | all of these: | any one of these: | N things:
  not / missing   it is not the case that ... | is not equal to | is something other than | is missing or null

parse_rule(text) -> (rule_dict, confident: bool, problems: list[str])
"""
import re

from .keywords import AGE_BANDS, ENTRY_MODES, EVENT_FIELD_SET, FEATURES, RAILS, SEGMENTS, VERDICTS

REASON_WORDS = [
    ("account takeover", "ACCOUNT_TAKEOVER"),
    ("mule activity", "MULE_ACTIVITY"),
    ("social engineering scam", "SOCIAL_ENGINEERING_SCAM"),
    ("social-engineering scam", "SOCIAL_ENGINEERING_SCAM"),
    ("card testing", "CARD_TESTING"),
    ("dormant reactivation", "DORMANT_REACTIVATION"),
    ("no fraud reason", "NONE"),
]
DECISION_RE = re.compile(
    r"\b(approve|approves|approved|approving|hold|holds|held|holding|decline|declines|declined|declining)\b",
    re.I)
NUM_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
             "nine": 9, "ten": 10}


class ParseError(Exception):
    pass


# --------------------------------------------------------------------------- helpers
def _normalize(text):
    t = text.replace("“", '"').replace("”", '"').replace("’", "'").replace("‘", "'")
    t = t.replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", t).strip()


class Ctx:
    def __init__(self):
        self.quotes = []   # quoted strings
        self.parens = []   # parenthetical texts
        self.lists = []    # parsed value lists
        self.tlists = []   # event-type list texts


def _protect_quotes(t, ctx):
    def rep(m):
        ctx.quotes.append(m.group(1))
        return f" QQ{len(ctx.quotes) - 1}QQ "
    return re.sub(r'"([^"]*)"', rep, t)


def _protect_parens(t, ctx):
    def rep(m):
        ctx.parens.append(m.group(1))
        return f" PP{len(ctx.parens) - 1}PP "
    prev = None
    while prev != t:
        prev = t
        t = re.sub(r"\(([^()]*)\)", rep, t)
    return t


def _expand(t, ctx):
    """Put parenthetical and type-list text back (for fact matching)."""
    t = re.sub(r"PP(\d+)PP", lambda m: " ( " + ctx.parens[int(m.group(1))] + " ) ", t)
    t = re.sub(r"TT(\d+)TT", lambda m: " " + ctx.tlists[int(m.group(1))] + " ", t)
    t = re.sub(r"PP(\d+)PP", lambda m: " ( " + ctx.parens[int(m.group(1))] + " ) ", t)
    return re.sub(r"\s+", " ", t).strip()


# --------------------------------------------------------------------------- outcome
def _extract_outcome(t):
    """Returns (decision, reason, freeze, stop, condition_text, problems)."""
    problems = []
    low = t.lower()
    spans = []

    stop = None
    m = re.search(r"(?:,?\s*(?:and|then|so)?\s*)(?:do not|don't|dont|never|not|no need to)\s+(?:check|evaluate|look\s+at|run|consider|apply)\s+any\s+(?:further|more|other|later)\s+rules?|"
                  r"(?:,?\s*(?:and|then|so)?\s*)no\s+(?:further|more|other|later)\s+rules?\s+(?:are|is|get|should\s+be|will\s+be)?\s*(?:checked|evaluated|looked\s+at|run)|"
                  r"(?:,?\s*(?:and|then|so)?\s*)(?:don't|do\s+not)\s+check\s+(?:anything|any\s+rules?)\s+(?:further|else|after\s+(?:it|this))", low)
    if m:
        stop = True
        spans.append(m.span())
    m2 = re.search(r"(?:,?\s*(?:and|then|but)?\s*)(?:keep|kept|keeps|continue|continues|carry\s+on|go\s+on)\s+(?:on\s+)?checking(?:\s+the\s+rest(?:\s+of\s+the\s+rules)?|\s+the\s+other\s+rules|\s+further\s+rules|\s+the\s+remaining\s+rules|\s+the\s+later\s+rules)?|"
                   r"(?:,?\s*(?:and|then|but)?\s*)the\s+rest\s+(?:are|is|get)\s+(?:still\s+)?checked", low)
    if m2 and stop is None:
        stop = False
        spans.append(m2.span())
    if stop is None:
        problems.append("stop not said")
        stop = False

    freeze = False
    m = re.search(r"(?:,?\s*(?:and|also|then)?\s*)(?:freeze|freezes|freezing|froze)\s+(?:the|this|their)\s+account|"
                  r"(?:,?\s*(?:and)?\s*)(?:the|this)\s+account\s+(?:is\s+|gets\s+|should\s+be\s+)?frozen", low)
    if m:
        freeze = True
        spans.append(m.span())

    reason = None
    rpos = None
    for words, code in REASON_WORDS:
        rm = re.search(r"(?:as\s+(?:an?\s+)?|for\s+(?:an?\s+)?|with\s+)?" + re.escape(words), low)
        if rm:
            if rpos is None or rm.start() < rpos[0]:
                reason, rpos = code, rm.span()
    if reason is None:
        problems.append("reason not said")
        reason = "NONE"

    decision = None
    dspan = None
    cands = [mm for mm in DECISION_RE.finditer(low)]
    if cands:
        best = None
        if rpos is not None:
            before = [c for c in cands if c.start() < rpos[0]]
            if before:
                best = before[-1]
            else:
                after = [c for c in cands if c.start() >= rpos[1]]
                best = after[0] if after else None
        if best is None:
            best = cands[0]
        w = best.group(1).lower()
        decision = "APPROVE" if w.startswith("approv") else ("DECLINE" if w.startswith("declin") else "HOLD")
        if rpos is not None and best.start() < rpos[0]:
            dspan = (best.start(), rpos[1])
        elif rpos is not None:
            dspan = (rpos[0], best.end())
        else:
            dspan = best.span()
            # swallow "it" / "it for the analysts"
            tail = re.match(r"\s+(?:it|this|the (?:payment|transaction|event))?(?:\s+for\s+(?:the\s+)?analysts?(?:\s+to\s+review)?)?", low[dspan[1]:])
            if tail:
                dspan = (dspan[0], dspan[1] + tail.end())
        spans.append(dspan)
    else:
        problems.append("decision not said")
        decision = "APPROVE"
    if rpos is not None and dspan is not None and not (dspan[0] <= rpos[0] and rpos[1] <= dspan[1]):
        spans.append(rpos)

    # remove the outcome spans -> condition text
    keep = []
    last = 0
    for a, b in sorted(spans):
        if a < last:
            a = last
        if b <= a:
            continue
        keep.append(t[last:a])
        keep.append(" ;; ")
        last = b
    keep.append(t[last:])
    cond = "".join(keep)
    if decision != "DECLINE":
        freeze = False
    return decision, reason, freeze, stop, cond, problems


LEADING = re.compile(
    r"^(?:\s|,|;|\.|:|-)*(?:(?:if|when|whenever|where|in case|provided that|once that matches|once it matches|"
    r"once this matches|in that case|then|and|so|but)\b(?:\s|,|;|\.|:)*)+", re.I)
TRAILING = re.compile(
    r"(?:\s|,|;|\.|:|-)*(?:\b(?:then|and|so|in that case|once that matches|once it matches)(?:\s|,|;|\.|:)*)*$", re.I)


def _clean_condition(cond):
    parts = [p for p in re.split(r"\s*;;\s*|(?<=[a-z0-9QPT])\.\s+(?=[A-Z])", cond)]
    chunks = []
    for p in parts:
        p = p.strip()
        p2 = LEADING.sub("", p)
        p2 = TRAILING.sub("", p2).strip(" ,.;:")
        if re.search(r"[A-Za-z0-9]", p2):
            chunks.append(p2)
    # The condition is the longest remaining chunk (outcome words are gone).
    if not chunks:
        return ""
    chunks.sort(key=len, reverse=True)
    main = chunks[0]
    main = re.sub(r"^(?:if|when|whenever)\s+", "", main, flags=re.I)
    return main.strip(" ,.;:")


# --------------------------------------------------------------------------- protection
TYPE_NOUN = (r"(?:an?\s+|the\s+)?(?:outgoing\s+payments?|transfers?|mfs\s+cash-?\s?outs?|cash-?\s?outs?|"
             r"card\s+payments?|bill\s+payments?|log-?\s?ins?|sim\s+swaps?|device\s+changes?|"
             r"password\s+resets?|beneficiary\s+adds?|salary\s+credits?|incoming\s+remittances?|"
             r"logged\s+in|made\s+(?:a\s+|any\s+)?(?:transfers?|mfs\s+cash-?\s?outs?|cash-?\s?outs?)|"
             r"sent\s+(?:a\s+)?transfers?|tried\s+to\s+log\s+in|log\s+in)")
TYPE_LIST_RE = re.compile(TYPE_NOUN + r"(?:(?:\s*,\s*(?:or\s+|and\s+)?|\s+or\s+|\s+and\s+)" + TYPE_NOUN + r")+", re.I)

ENUM_ITEM = (r"(?i:expat\s+famil(?:y|ies)|elderly(?:\s+customers?)?|students?|salaried(?:\s+customers?)?|"
             r"business(?:\s+customers?)?|general(?:\s+customers?)?|online|in\s+person|(?:a\s+)?point\s+of\s+sale|"
             r"fraud|legit)(?![a-z])")
TYPE_ITEM = (r"(?i:(?:an?\s+)?(?:mfs\s+cash-?\s?outs?|cash-?\s?outs?|transfers?|card\s+payments?|bill\s+payments?|"
             r"log-?\s?ins?|sim\s+swaps?|device\s+changes?|password\s+resets?|beneficiary\s+adds?|salary\s+credits?|"
             r"incoming\s+remittances?|analyst\s+verdicts?))(?![a-z])")
ITEM = r"(?:" + ENUM_ITEM + r"|" + TYPE_ITEM + r"|QQ\d+QQ|(?i:the\s+number)\s+-?\d+|(?i:the\s+string)\s+QQ\d+QQ|\d+-\d+|\d+\+|-?\d+(?!\d)|(?i:true|false|null)\b|(?!(?:LL|QQ|PP|TT)\d+(?:LL|QQ|PP|TT))[A-Z][A-Z0-9_]*(?![a-z]))"
LIST_RE = re.compile(
    r"(?i:\b(?:((?:came|comes|is|was)\s+from)\s+(one|none)\s+of|"
    r"(is\s+one\s+of|is\s+any\s+of|is\s+none\s+of|is\s+not\s+one\s+of|contains\s+any\s+of))"
    r"(?:\s+(?:these|the\s+following)(?:\s+[a-z]+)?)?\s*,?\s*(?:ignoring\s+case)?\s*:?)\s*"
    r"(" + ITEM + r"(?:(?:\s*,\s*(?:(?i:or|and)\s+)?|\s+(?i:or|and)\s+)" + ITEM + r")*)")
EMPTY_LIST_RE = re.compile(
    r"\b(is\s+one\s+of|is\s+none\s+of|contains\s+any\s+of)\s+(?:these\s*,?\s*(?:ignoring\s+case)?\s*:?\s*)?"
    r"an\s+empty\s+list(?:\s+of\s+(?:values|strings|words))?(?:\s*,?\s*which\s+is\s+(?:never|always)\s+true)?", re.I)
EMPTY_GROUP_RE = re.compile(
    r"\b(all|any\s+one|any|at\s+least\s+one)\s+of\s+an\s+empty\s+list\s+of\s+conditions"
    r"(?:\s+(?:are|is)\s+met)?(?:\s*,?\s*which\s+is\s+(?:never|always)\s+true)?", re.I)


def _item_value(tok, ctx):
    tok = tok.strip()
    m = re.match(r"^QQ(\d+)QQ$", tok)
    if m:
        return ctx.quotes[int(m.group(1))]
    m = re.match(r"^the\s+string\s+QQ(\d+)QQ$", tok, re.I)
    if m:
        return ctx.quotes[int(m.group(1))]
    m = re.match(r"^the\s+number\s+(-?\d+)$", tok, re.I)
    if m:
        return int(m.group(1))
    if re.match(r"^-?\d+$", tok):
        return int(tok)
    if tok.lower() == "true":
        return True
    if tok.lower() == "false":
        return False
    if tok.lower() == "null":
        return None
    w = re.sub(r"\s+", " ", tok.lower())
    tw = _type_word(tok) if re.search(r"[a-z]", tok) else None
    if tw:
        return tw
    for rx, val in PLAIN_ENUM:
        if re.fullmatch(rx, w):
            return val
    return tok


PLAIN_ENUM = [
    (r"expat famil(?:y|ies)", "EXPAT_FAMILY"), (r"elderly(?: customers?)?", "ELDERLY"), (r"students?", "STUDENT"),
    (r"salaried(?: customers?)?", "SALARIED"), (r"business(?: customers?)?", "BUSINESS"),
    (r"general(?: customers?)?", "GENERAL"), (r"online", "ONLINE"), (r"in person|(?:a )?point of sale", "POS"),
    (r"fraud", "FRAUD"), (r"legit", "LEGIT"),
]


def _split_items(s):
    items = re.split(r"\s*,\s*(?:or\s+|and\s+)?|\s+or\s+|\s+and\s+", s.strip())
    return [i for i in items if i]


def _protect(cond, ctx):
    t = cond
    # noun phrases with a built-in "or" (one fact, not two conditions)
    t = re.sub(r"\b(city|district|town|place)\s+or\s+(city|district|town|place)\b", r"\1/\2", t, flags=re.I)
    t = re.sub(r"\(?\s*both\s+ends\s+(?:of\s+the\s+window\s+)?(?:are\s+)?included\s*\)?", " ", t, flags=re.I)
    t = re.sub(r",?\s*\b(?:and\s+)?on\s+top\s+of\s+(?:both\s+of\s+)?(?:those|that|these|this|them)(?:\s+(?:two|three|conditions))?\s*,?", " , and ", t, flags=re.I)
    t = re.sub(r",\s*(including this one|this one included|counting this one|not counting this one|excluding this one|this one excluded|including the current one|not including this one)\s*,?",
               r" \1 ", t, flags=re.I)

    def emp(m):
        word = m.group(1).lower()
        ctx.lists.append([])
        op = "contains any of" if word.startswith("contains") else ("is none of" if "none" in word else "is one of")
        return f" {op} LL{len(ctx.lists) - 1}LL "
    def lst(m):
        ctx.lists.append([_item_value(x, ctx) for x in _split_items(m.group(4))])
        prefix = ""
        if m.group(1):
            prefix = m.group(1) + " "
            op = "is none of" if m.group(2).lower() == "none" else "is one of"
        else:
            word = m.group(3).lower()
            if word.startswith("contains"):
                op = "contains any of"
            elif "none" in word or "not one" in word:
                op = "is none of"
            else:
                op = "is one of"
        return f" {prefix}{op} LL{len(ctx.lists) - 1}LL "
    t = LIST_RE.sub(lst, t)
    t = EMPTY_LIST_RE.sub(emp, t)

    def tl(m):
        ctx.tlists.append(m.group(0))
        return f" TT{len(ctx.tlists) - 1}TT "
    t = TYPE_LIST_RE.sub(tl, t)

    t = re.sub(r"\bis\s+missing\s+or\s+(?:is\s+)?null\b", " ISMISSINGORNULL ", t, flags=re.I)
    t = re.sub(r"\bor\s+more\b", "ORMORE", t, flags=re.I)
    t = re.sub(r"\bor\s+less\b", "ORLESS", t, flags=re.I)
    t = re.sub(r"\bor\s+fewer\b", "ORLESS", t, flags=re.I)
    t = re.sub(r"\bor\s+(?:above|higher|greater)\b", "ORMORE", t, flags=re.I)
    t = re.sub(r"\bor\s+(?:below|lower|under)\b", "ORLESS", t, flags=re.I)

    def eg(m):
        w = m.group(1).lower()
        return " EMPTYALL " if w == "all" else " EMPTYANY "
    t = EMPTY_GROUP_RE.sub(eg, t)
    return re.sub(r"\s+", " ", t).strip()


# --------------------------------------------------------------------------- structure
TRUE_TAIL = r"(?:\s+(?:are|is)\s+(?:all\s+|both\s+)?(?:true|met|the\s+case)|\s+(?:all\s+|both\s+)?(?:hold|apply|come\s+together))?"
GROUP_ALL = re.compile(
    r"^(?:both\s+of\s+(?:these|the\s+following)(?:\s+\w+)?(?:\s+(?:things|conditions))?" + TRUE_TAIL + r"|"
    r"all\s+(?:of\s+)?(?:these|the\s+following)(?:\s+\w+)?(?:\s+(?:things|conditions))?" + TRUE_TAIL + r"|"
    r"each\s+of\s+(?:these|the\s+following)(?:\s+\w+)?(?:\s+(?:things|conditions))?" + TRUE_TAIL + r"|"
    r"every\s+one\s+of\s+(?:these|the\s+following)(?:\s+\w+)?(?:\s+(?:things|conditions))?" + TRUE_TAIL + r"|"
    r"all\s+(?:two|three|four|five|six|\d+)\s+of\s+(?:these|the\s+following)(?:\s+(?:things|conditions))?" + TRUE_TAIL + r")\s*:", re.I)
GROUP_ANY = re.compile(
    r"^(?:either\s+(?:one\s+)?of\s+(?:these|the\s+following)(?:\s+\w+)?(?:\s+(?:things|conditions))?(?:\s+(?:holds?|is\s+true|applies))?|"
    r"any\s+one\s+of\s+(?:these|the\s+following)(?:\s+\w+)?(?:\s+(?:things|conditions))?(?:\s+(?:holds?|is\s+true|applies))?|"
    r"any\s+of\s+(?:these|the\s+following)(?:\s+\w+)?(?:\s+(?:things|conditions))?(?:\s+(?:holds?|is\s+true|applies))?|"
    r"at\s+least\s+one\s+of\s+(?:these|the\s+following)(?:\s+\w+)?(?:\s+(?:things|conditions))?(?:\s+(?:holds?|is\s+true|applies))?|"
    r"one\s+or\s+more\s+of\s+(?:these|the\s+following)(?:\s+\w+)?(?:\s+(?:things|conditions))?(?:\s+(?:holds?|is\s+true|applies))?)\s*:", re.I)
GROUP_SPOKEN = re.compile(
    r"^(?:(?:these|the\s+following|the)\s+)?(?:two|three|four|five|six|seven|eight|\d+)\s+(?:things|conditions|checks)"
    + TRUE_TAIL + r"\s*:", re.I)
NOT_RE = re.compile(r"^(?:it\s+is\s+|it's\s+|is\s+)?not\s+(?:the\s+case|true|so)\s+that\b", re.I)


def _tokenize(s):
    toks = []
    i = 0
    n = len(s)
    buf = []

    def flush():
        txt = "".join(buf).strip()
        if txt:
            toks.append(("TEXT", txt))
        buf.clear()

    while i < n:
        rest = s[i:]
        at_word_start = i == 0 or not (s[i - 1].isalnum() or s[i - 1] in "_'")
        if at_word_start:
            m = NOT_RE.match(rest)
            if m:
                flush(); toks.append(("NOT",)); i += m.end(); continue
            m = GROUP_ALL.match(rest)
            if m:
                flush(); toks.append(("GROUP", "all")); i += m.end(); continue
            m = GROUP_ANY.match(rest)
            if m:
                flush(); toks.append(("GROUP", "any")); i += m.end(); continue
            m = GROUP_SPOKEN.match(rest)
            if m:
                flush(); toks.append(("GROUP", "spoken")); i += m.end(); continue
            m = re.match(r"both\b", rest, re.I)
            if m:
                flush(); toks.append(("BOTH",)); i += m.end(); continue
            m = re.match(r"either\b", rest, re.I)
            if m:
                flush(); toks.append(("EITHER",)); i += m.end(); continue
            m = re.match(r"and\b", rest, re.I)
            if m:
                flush(); toks.append(("AND",)); i += m.end(); continue
            m = re.match(r"or\b", rest, re.I)
            if m:
                flush(); toks.append(("OR",)); i += m.end(); continue
            m = re.match(r"EMPTYALL\b", rest)
            if m:
                flush(); toks.append(("EMPTY", "all")); i += m.end(); continue
            m = re.match(r"EMPTYANY\b", rest)
            if m:
                flush(); toks.append(("EMPTY", "any")); i += m.end(); continue
        if s[i] == ";":
            flush(); toks.append(("SEMI",)); i += 1; continue
        if s[i] == ",":
            flush(); toks.append(("COMMA",)); i += 1; continue
        if s[i] == ":":
            flush(); toks.append(("COLON",)); i += 1; continue
        buf.append(s[i])
        i += 1
    flush()
    return toks


OP_HINT = re.compile(r"\b(?:is|isn't|was|wasn't|are|were|equals?|has|have|had|hasn't|haven't)\b|ORMORE|ORLESS|ISMISSINGORNULL|"
                     r"\bat\s+(?:least|most)\b|\b(?:more|less|fewer)\s+than\b|LL\d+LL|\bcontains\b|\bmissing\b", re.I)


TYPE_STMT_RE = re.compile(r"^(?:it's|it\s+is|this\s+is|the\s+event\s+is|this\s+event\s+is|the\s+payment\s+is)\s+(not\s+)?(?:an?\s+)?(.+?)$")


def _type_statement(low):
    m = TYPE_STMT_RE.match(low.strip())
    if m:
        tw = _type_word(m.group(2))
        if tw:
            return {"fact": "event.type", "op": "neq" if m.group(1) else "eq", "value": tw}
    return None


def _is_fragment(txt):
    """A piece of one condition that a comma split off (no subject, or no operator at all)."""
    low = txt.lower().strip()
    if _type_statement(low):
        return False
    if re.match(r"^(?:is|isn't|was|wasn't|are|were|equals?)\b", low):
        return True
    if re.match(r"^(?:in|within|during|over|for|from|to|of|by|with|counted|counting|including|not\s+counting|"
                r"excluding|this\s+one|before|whose|which|that\s+(?:is|was))\b", low) and not OP_HINT.search(low):
        return True
    if not OP_HINT.search(txt) and _boolean_statement(low) is None and not re.search(r"\d", low):
        for rx, _, _ in ENUM_WORDS:
            if re.search(rx, txt, re.I):
                return False
        return True
    return False


def _merge_fragments(toks):
    changed = True
    while changed:
        changed = False
        for i, tok in enumerate(toks):
            if tok[0] != "TEXT" or not _is_fragment(tok[1]):
                continue
            if i >= 2 and toks[i - 1][0] == "COMMA" and toks[i - 2][0] == "TEXT":
                toks[i - 2:i + 1] = [("TEXT", toks[i - 2][1] + ", " + tok[1])]
                changed = True
                break
            if i + 2 < len(toks) and toks[i + 1][0] == "COMMA" and toks[i + 2][0] == "TEXT" and \
                    (i == 0 or toks[i - 1][0] != "TEXT"):
                toks[i:i + 3] = [("TEXT", tok[1] + ", " + toks[i + 2][1])]
                changed = True
                break
    return toks


class _P:
    def __init__(self, toks, leaf_fn):
        self.t = toks
        self.i = 0
        self.leaf = leaf_fn

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def kind(self):
        p = self.peek()
        return p[0] if p else None

    def eat(self):
        tok = self.t[self.i]
        self.i += 1
        return tok

    def _sub(self, stops):
        # a group list ("three things: a, b, and c") may use commas/and/or itself
        if self.kind() == "GROUP" or (self.kind() == "NOT" and self.i + 1 < len(self.t) and self.t[self.i + 1][0] == "GROUP"):
            return self.item(stops)
        return self.item(stops | {"COMMA", "AND", "OR"})

    def _semi_ahead(self, stops):
        """Semicolons split this level only if no group header ("any one of these:") comes first;
        semicolons after a header's colon belong to that header's list."""
        if "SEMI" in stops:
            return False
        for tok in self.t[self.i:]:
            if tok[0] == "GROUP":
                return False
            if tok[0] == "SEMI":
                return True
        return False

    def _semi_list(self, stops):
        """'a; either b or c; and any one of these: d, e, or f' -> items split on ';'."""
        inner = stops | {"SEMI"}
        items = [self.seq(inner)]
        conns = []
        while self.kind() == "SEMI":
            self.eat()
            c = None
            while self.kind() in ("COMMA", "AND", "OR"):
                k = self.eat()[0]
                if k in ("AND", "OR"):
                    c = k
            if self.peek() is None:
                break
            conns.append(c)
            items.append(self.seq(inner))
        return items, conns

    def seq(self, stops):
        """Items joined by commas / and / or until a stop token."""
        if self._semi_ahead(stops):
            items, conns = self._semi_list(stops)
            if len(items) == 1:
                return items[0]
            named = [c for c in conns if c]
            return {"any" if named and all(c == "OR" for c in named) else "all": items}
        items = [self._sub(stops)]
        conns = []
        while self.kind() in ("COMMA", "AND", "OR") and self.kind() not in stops:
            c = None
            while self.kind() in ("COMMA", "AND", "OR") and self.kind() not in stops:
                k = self.eat()[0]
                if k in ("AND", "OR"):
                    c = k
            if self.peek() is None:
                break
            conns.append(c)
            items.append(self._sub(stops))
        if len(items) == 1:
            return items[0]
        named = [c for c in conns if c]
        comb = "any" if named and all(c == "OR" for c in named) else "all"
        return {comb: items}

    def item(self, stops):
        k = self.kind()
        if k is None:
            raise ParseError("unexpected end")
        if k == "NOT":
            self.eat()
            if self.kind() == "COMMA":
                self.eat()
            return {"not": self.item(stops)}
        if k == "BOTH":
            self.eat()
            a = self.item(stops | {"AND"})
            while self.kind() == "COMMA":
                self.eat()
            if self.kind() != "AND":
                raise ParseError("both without and")
            self.eat()
            b = self.item(stops)
            return {"all": [a, b]}
        if k == "EITHER":
            self.eat()
            a = self.item(stops | {"OR"})
            while self.kind() == "COMMA":
                self.eat()
            if self.kind() != "OR":
                raise ParseError("either without or")
            self.eat()
            b = self.item(stops)
            return {"any": [a, b]}
        if k == "GROUP":
            comb = self.eat()[1]
            if self.kind() == "COLON":
                self.eat()
            items, conns = self.group_items(stops)
            if comb == "spoken":
                named = [c for c in conns if c]
                comb = "any" if named and named[-1] == "OR" else "all"
            return {comb: items}
        if k == "EMPTY":
            return {self.eat()[1]: []}
        if k == "TEXT":
            return self.leaf(self.eat()[1])
        raise ParseError(f"unexpected {k}")

    def group_items(self, stops):
        if self._semi_ahead(stops):
            return self._semi_list(stops)
        items = [self.item(stops | {"COMMA", "AND", "OR"})]
        conns = []
        while self.kind() in ("COMMA", "AND", "OR") and self.kind() not in stops:
            c = None
            while self.kind() in ("COMMA", "AND", "OR") and self.kind() not in stops:
                k = self.eat()[0]
                if k in ("AND", "OR"):
                    c = k
            if self.peek() is None:
                break
            conns.append(c)
            items.append(self.item(stops | {"COMMA", "AND", "OR"}))
        return items, conns


# --------------------------------------------------------------------------- leaves
CMP_PATTERNS = [
    # (regex, op) ; group 'n' is the number
    (r"(?P<n>-?\d+)(?P<u>\s+(?:taka|tk|bdt|minutes?|mins?|days?|times?|hours?)(?:\s+ago)?)?\s*ORMORE", "gte"),
    (r"(?P<n>-?\d+)(?P<u>\s+(?:taka|tk|bdt|minutes?|mins?|days?|times?|hours?)(?:\s+ago)?)?\s*ORLESS", "lte"),
    (r"\bat\s+least\s+(?P<n>-?\d+)(?P<u>\s+(?:taka|tk|bdt|minutes?|mins?|days?|times?)(?:\s+ago)?)?", "gte"),
    (r"\bno\s+(?:more|greater)\s+than\s+(?P<n>-?\d+)(?P<u>\s+(?:taka|tk|bdt|minutes?|mins?|days?|times?)(?:\s+ago)?)?", "lte"),
    (r"\bno\s+(?:less|fewer)\s+than\s+(?P<n>-?\d+)(?P<u>\s+(?:taka|tk|bdt|minutes?|mins?|days?|times?)(?:\s+ago)?)?", "gte"),
    (r"\bat\s+most\s+(?P<n>-?\d+)(?P<u>\s+(?:taka|tk|bdt|minutes?|mins?|days?|times?)(?:\s+ago)?)?", "lte"),
    (r"\b(?:more|greater|higher|larger|bigger)\s+than\s+(?P<n>-?\d+)(?P<u>\s+(?:taka|tk|bdt|minutes?|mins?|days?|times?)(?:\s+ago)?)?", "gt"),
    (r"\b(?:less|fewer|lower|smaller)\s+than\s+(?P<n>-?\d+)(?P<u>\s+(?:taka|tk|bdt|minutes?|mins?|days?|times?)(?:\s+ago)?)?", "lt"),
]


def _find_comparators(s):
    found = []
    for rx, op in CMP_PATTERNS:
        for m in re.finditer(rx, s, re.I):
            # skip the window number of "in the N minutes before"
            found.append((m.start(), m.end(), op, int(m.group("n")), (m.group("u") or "").lower()))
    # drop overlaps (keep longest)
    found.sort(key=lambda x: (x[0], -(x[1] - x[0])))
    out = []
    for f in found:
        if out and f[0] < out[-1][1]:
            continue
        out.append(f)
    return out


def _is_filter_cmp(c, s_low):
    _, _, op, n, _ = c
    if n == 10000 and op == "gte" and ("device" in s_low):
        return True
    if n == 100 and op == "lte" and "card" in s_low:
        return True
    return False


def _value_token(v, ctx):
    v = v.strip().strip(",.;:")
    m = re.match(r"^(?:the\s+string\s+)?QQ(\d+)QQ$", v, re.I)
    if m:
        return True, ctx.quotes[int(m.group(1))]
    m = re.match(r"^(?:the\s+number\s+)?(-?\d+)(?:\s+(?:taka|tk|bdt|minutes?|days?))?$", v, re.I)
    if m:
        return True, int(m.group(1))
    if v.lower() in ("true", "false"):
        return True, v.lower() == "true"
    if v.lower() == "null":
        return True, None
    if re.match(r"^[A-Z][A-Z0-9_]*$", v) or v in AGE_BANDS:
        return True, v
    w = re.sub(r"\s+", " ", v.lower())
    m = re.fullmatch(r"(?:in\s+the\s+|an?\s+|the\s+)?(.+?)(?:\s+(?:customer\s+segment|segment|customers?))?", w)
    for cand in (w, m.group(1) if m else w):
        for rx, val in PLAIN_ENUM:
            if re.fullmatch(rx, cand):
                return True, val
    return False, None


ENUM_WORDS = [
    # (regex, fact, value)
    (r"\b(?:sent|made|paid|going|goes|went|moved|moves|travels|routed)\s+(?:by|over|via|through|on|using|across)\s+(?:the\s+)?(NPSB|BEFTN|RTGS|INTERNAL)\b", "event.rail", None),
    (r"\b(?:an?|the)\s+(NPSB|BEFTN|RTGS)\s+transfer\b", "event.rail", None),
    (r"\b(?:an?\s+)?internal\s+transfer\b", "event.rail", "INTERNAL"),
    (r"\b(?:used|made|paid|done|happened)\s+online\b|\bonline\s+(?:card\s+)?(?:payment|purchase)\b", "event.entry_mode", "ONLINE"),
    (r"\bat\s+(?:a\s+)?point\s+of\s+sale\b|\b(?:used|made|paid)\s+in\s+person\b|\bin-store\b|\bPOS\s+(?:card\s+)?payment\b", "event.entry_mode", "POS"),
    (r"\belderly\b", "event.customer.segment", "ELDERLY"),
    (r"\bstudents?\b", "event.customer.segment", "STUDENT"),
    (r"\bsalaried\b", "event.customer.segment", "SALARIED"),
    (r"\bbusiness\s+customers?\b", "event.customer.segment", "BUSINESS"),
    (r"\bexpat[\s_-]+famil(?:y|ies)\b", "event.customer.segment", "EXPAT_FAMILY"),
    (r"\bgeneral\s+customers?\b|\bgeneral\s+segment\b", "event.customer.segment", "GENERAL"),
]
AGE_PHRASES = [
    (r"\baged\s+60\s*(?:ORMORE|\+|and\s+(?:over|above))|\b60\+", "60+"),
    (r"\baged\s+18\s*(?:-|to|through)\s*25\b|\b18-25\b", "18-25"),
    (r"\baged\s+26\s*(?:-|to|through)\s*35\b|\b26-35\b", "26-35"),
    (r"\baged\s+36\s*(?:-|to|through)\s*45\b|\b36-45\b", "36-45"),
    (r"\baged\s+46\s*(?:-|to|through)\s*59\b|\b46-59\b", "46-59"),
]


class LeafError(Exception):
    pass


INT_FACTS = {"event.amount", "event.customer.account_age_days", "event.customer.last_active_days",
             "event.customer.avg_monthly_out", "event.ref_seq", "account.balance", "txn.hour",
             "txn.amount_pct_of_monthly_avg", "counterparty.first_seen_days", "counterparty.mins_since_beneficiary_add"}
BOOL_FACTS = {"txn.geo_is_home", "counterparty.is_new", "counterparty.confirmed_fraud", "event.success"}


def _fact_type(f):
    if f in INT_FACTS:
        return "int"
    if f in BOOL_FACTS:
        return "bool"
    if f in FEATURES:
        return "str" if FEATURES[f]["kind"] == "last" else "int"
    if f in EVENT_FIELD_SET:
        return "str"
    return None


def _vtype(v):
    return "bool" if type(v) is bool else "int" if type(v) is int else "str" if type(v) is str else "other"


def _type_ok(node, low):
    ft = _fact_type(node.get("fact", ""))
    op = node.get("op")
    if ft is None or op == "is_missing":
        return True
    if re.search(r"\bthe\s+(?:number|string|boolean)\b", low):
        return True                      # the desk named a deliberate type mismatch
    if op in ("gt", "gte", "lt", "lte"):
        return ft == "int"
    if op == "contains_any":
        return ft == "str"
    vals = node.get("value") if op in ("in", "not_in") else [node.get("value")]
    return all(_vtype(v) == ft for v in (vals or []))


def make_leaf_parser(ctx, problems):
    def leaf(text):
        raw = text
        s = re.sub(r"\s+", " ", raw).strip(" ,.;:")
        s = re.sub(r"^(?:that|whether)\s+", "", s, flags=re.I)
        exp = _expand(s, ctx)
        low = exp.lower()
        try:
            node = _leaf(s, exp, low, ctx)
            named = bool(re.search(r"\bthe\s+(?:number|string|boolean)\b", getattr(ctx, "raw", ""), re.I))
            if not node.get("_unparsed") and not named and not _type_ok(node, low):
                problems.append(f"type mismatch: {node} from {raw!r}")
            return node
        except LeafError as e:
            problems.append(f"leaf: {raw!r}: {e}")
            return {"fact": "unparsed." + re.sub(r"\W+", "_", low)[:40], "op": "eq", "value": True,
                    "_unparsed": True}
    return leaf


def _list_of(s, ctx):
    m = re.search(r"LL(\d+)LL", s)
    return ctx.lists[int(m.group(1))] if m else None


def _leaf(s, exp, low, ctx):
    # --- age bands said in words ("aged 60 or more" means "60+", not a number)
    if re.search(r"\b(?:aged?|age\s+band)\b", low):
        for rx, band in AGE_PHRASES:
            if re.search(rx, exp, re.I):
                negate = bool(re.search(r"\bnot\b|\bisn't\b", low))
                if re.search(r"\bis\s+none\s+of\b|\bis\s+one\s+of\b", low):
                    break
                return {"fact": "event.customer.age_band", "op": "neq" if negate else "eq", "value": band}

    # --- is missing or null (unless a comparison follows: then it is a filter inside the subject)
    miss_at = s.find("ISMISSINGORNULL")
    later_cmp = miss_at >= 0 and any(c[0] > miss_at for c in _find_comparators(s))
    if not later_cmp and ("ismissingornull" in low or re.search(r"\bis\s+(?:missing|null|absent)\b", low)):
        subj = re.sub(r"ISMISSINGORNULL|\bis\s+(?:missing|null|absent)\b.*$", "", exp, flags=re.I)
        return {"fact": _fact(subj, exp, low, ctx), "op": "is_missing", "value": None}

    # --- lists
    m = re.search(r"\b(is one of|is none of|contains any of)\s+LL(\d+)LL", s, re.I)
    if m:
        op = {"is one of": "in", "is none of": "not_in", "contains any of": "contains_any"}[m.group(1).lower()]
        vals = ctx.lists[int(m.group(2))]
        subj = s[:m.start()]
        fact = _fact(_expand(subj, ctx), exp, low, ctx)
        fact = _fix_by_values(fact, vals)
        vals = [_coerce_enum(fact, v) for v in vals]
        return {"fact": fact, "op": op, "value": vals}

    # --- not equal
    m = re.search(r"\b(?:is\s+not\s+equal\s+to|is\s+something\s+other\s+than|does\s+not\s+equal|is\s+different\s+from|isn't\s+equal\s+to|is\s+not)\s+(.+)$", s, re.I)
    if m:
        ok, val = _value_token(m.group(1), ctx)
        if ok:
            subj = s[:m.start()]
            fact = _fix_by_values(_fact(_expand(subj, ctx), exp, low, ctx), [val])
            return {"fact": fact, "op": "neq", "value": _coerce_enum(fact, val)}

    # --- numeric comparisons
    cmps = _find_comparators(s)
    if cmps:
        chosen = None
        if len(cmps) > 1:
            non_filter = [c for c in cmps if not _is_filter_cmp(c, low)]
            chosen = non_filter[-1] if non_filter else cmps[-1]
        else:
            chosen = cmps[0]
        a, b, op, n, unit = chosen
        subj = (s[:a] + " " + s[b:]).strip()
        subj_exp = _expand(subj, ctx)
        hint = {"ago": "ago" in unit, "days": "day" in unit, "times": "time" in unit, "bare": unit.strip() == ""}
        fact = _fact(subj_exp, exp, low, ctx, hint)
        return {"fact": fact, "op": op, "value": n}

    # --- enum words said plainly ("sent by RTGS", "elderly customers")
    for rx, fact, val in ENUM_WORDS:
        mm = re.search(rx, exp, re.I)
        if mm and not re.search(r"\bsegment\b|\brail\b", low.replace("segment", "segment")) or (mm and fact == "event.rail"):
            if mm:
                v = val if val is not None else mm.group(1).upper()
                neg = bool(re.search(r"\b(?:not|isn't|wasn't|never)\b", low))
                return {"fact": fact, "op": "neq" if neg else "eq", "value": v}

    # --- equality "X is V" / "X equals V"
    for m in re.finditer(r"\b(?:is\s+equal\s+to|is\s+exactly|equals|is|was|are|were)\s+", s, re.I):
        ok, val = _value_token(s[m.end():], ctx)
        if ok:
            subj = s[:m.start()]
            fact = _fix_by_values(_fact(_expand(subj, ctx), exp, low, ctx), [val])
            return {"fact": fact, "op": "eq", "value": _coerce_enum(fact, val)}

    # --- "it's an MFS cash-out" -> event.type
    ts = _type_statement(low)
    if ts:
        return ts

    # --- boolean statements
    b = _boolean_statement(low)
    if b:
        return b
    raise LeafError("no operator")


EVENT_TYPE_KEYS = {"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY", "LOGIN", "SIM_SWAP", "DEVICE_CHANGE",
                   "PASSWORD_RESET", "BENEFICIARY_ADD", "SALARY_CREDIT", "REMITTANCE_IN", "ANALYST_VERDICT"}


def _fix_by_values(fact, vals):
    """A generic subject ("the customer", "it") whose values are all one enum names that enum's fact."""
    if not vals or not all(type(v) is str for v in vals):
        return fact
    generic = fact in ("event.customer.id", "event.account_id", "event.device_id", "event.card_id") or \
        fact.startswith("unparsed") or fact.startswith("undefined")
    if not generic:
        return fact
    up = [v.upper() for v in vals]
    if all(v in SEGMENTS for v in up):
        return "event.customer.segment"
    if all(v in AGE_BANDS for v in vals):
        return "event.customer.age_band"
    if all(v in RAILS for v in up):
        return "event.rail"
    if all(v in ENTRY_MODES for v in up):
        return "event.entry_mode"
    if all(v in EVENT_TYPE_KEYS for v in up):
        return "event.type"
    return fact


def _coerce_enum(fact, v):
    if type(v) is not str:
        return v
    if fact == "event.rail" and v.upper() in RAILS:
        return v.upper()
    if fact == "event.customer.segment":
        u = v.upper().replace(" ", "_")
        if u in SEGMENTS:
            return u
    if fact == "event.entry_mode" and v.upper() in ENTRY_MODES:
        return v.upper()
    if fact == "event.verdict" and v.upper() in VERDICTS:
        return v.upper()
    if fact == "event.type":
        return _type_word(v) or v
    return v


TYPE_WORDS = [
    (r"^(?:an?\s+)?transfers?$", "TRANSFER"), (r"^(?:an?\s+)?(?:mfs\s+)?cash-?\s?outs?$", "MFS_CASHOUT"),
    (r"^(?:an?\s+)?card\s+payments?$", "CARD_TXN"), (r"^(?:an?\s+)?bill\s+payments?$", "BILL_PAY"),
    (r"^(?:an?\s+)?log-?\s?ins?$", "LOGIN"), (r"^(?:an?\s+)?sim\s+swaps?$", "SIM_SWAP"),
    (r"^(?:an?\s+)?device\s+changes?$", "DEVICE_CHANGE"), (r"^(?:an?\s+)?password\s+resets?$", "PASSWORD_RESET"),
    (r"^(?:an?\s+)?beneficiary\s+adds?$", "BENEFICIARY_ADD"), (r"^(?:an?\s+)?salary\s+credits?$", "SALARY_CREDIT"),
    (r"^(?:an?\s+)?incoming\s+remittances?$", "REMITTANCE_IN"), (r"^(?:an?\s+)?analyst\s+verdicts?$", "ANALYST_VERDICT"),
]


def _type_word(v):
    for rx, t in TYPE_WORDS:
        if re.match(rx, v.strip(), re.I):
            return t
    if v.upper() in ("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY", "LOGIN", "SIM_SWAP", "DEVICE_CHANGE",
                     "PASSWORD_RESET", "BENEFICIARY_ADD", "SALARY_CREDIT", "REMITTANCE_IN", "ANALYST_VERDICT"):
        return v.upper()
    return None


def _boolean_statement(low):
    neg = bool(re.search(r"\b(?:not|isn't|wasn't|hasn't|haven't|has\s+not|have\s+not|no\s+longer)\b", low))
    if re.search(r"never\s+paid\s+(?:them\s+|this\s+payee\s+|that\s+payee\s+)?before|new\s+payee|payee\s+(?:is|was)\s+new|"
                 r"first\s+time\s+(?:paying|they\s+pay|this\s+customer\s+pays)|not\s+paid\s+before|has\s+never\s+paid", low):
        polarity = True
        if re.search(r"\b(?:not|isn't)\s+(?:a\s+)?new\b|\bhas\s+paid\s+before|\bhave\s+paid\s+before|already\s+paid", low):
            polarity = False
        return {"fact": "counterparty.is_new", "op": "eq", "value": polarity}
    if re.search(r"\b(?:has|have)\s+(?:already\s+)?paid\s+(?:this\s+payee\s+|them\s+|that\s+payee\s+)?before|payee\s+(?:is|was)\s+not\s+new|known\s+payee", low):
        return {"fact": "counterparty.is_new", "op": "eq", "value": False}
    if re.search(r"confirmed\s+(?:as\s+)?(?:an?\s+)?fraud|fraudster", low):
        return {"fact": "counterparty.confirmed_fraud", "op": "eq", "value": not neg}
    if re.search(r"(?:place|geo|city|location|district|where)\b.*\b(?:is|was|matches|equals)\b.*\b(?:usual|home)\s+(?:city|district|geo|place|location|town)", low):
        return {"fact": "txn.geo_is_home", "op": "eq", "value": not neg}
    if re.search(r"\bhome\b", low) and re.search(r"\b(?:made|done|from|in|at|city|district|geo|place)\b", low):
        away = bool(re.search(r"away\s+from|outside|other\s+than|not\s+(?:in|at|from)", low))
        return {"fact": "txn.geo_is_home", "op": "eq", "value": not (neg or away)}
    if re.search(r"\blog(?:-|\s)?in\b|\blogin\b", low) and re.search(r"succe|work|fail", low):
        ok = not bool(re.search(r"fail|did\s+not|didn't|unsuccess", low))
        return {"fact": "event.success", "op": "eq", "value": ok}
    return None


# --------------------------------------------------------------------------- facts
def _window(low):
    m = re.search(r"(\d+)\s*(?:-\s*)?minutes?\s+(?:before|prior|preceding|leading\s+up)", low)
    if not m:
        m = re.search(r"(?:last|past|previous|preceding)\s+(\d+)\s*minutes?", low)
    if not m:
        m = re.search(r"(?:in|within|over|during)\s+(?:the\s+)?(\d+)\s*minutes?", low)
    return int(m.group(1)) if m else None


def _inc(low):
    if re.search(r"not\s+counting\s+this|excluding\s+this|this\s+one\s+excluded|not\s+including\s+this|other\s+than\s+this\s+one|"
                 r"before\s+this\s+one\s+only|this\s+one\s+does\s+not\s+count|without\s+this\s+one", low):
        return False
    if re.search(r"including\s+this|this\s+one\s+included|counting\s+this|this\s+one\s+(?:also\s+)?counts|"
                 r"current\s+one\s+(?:too|included|also)|plus\s+this\s+one|as\s+well\s+as\s+this\s+one|"
                 r"this\s+(?:one|transfer|payment|cash-?out)\s+(?:too|as\s+well|included)|also\s+count", low):
        return True
    return None


def _key(low):
    if re.search(r"same\s+card|this\s+card|that\s+card|the\s+card\b", low):
        return "card"
    if re.search(r"same\s+device|this\s+device|that\s+device|the\s+device\b", low):
        return "device"
    if re.search(r"same\s+payee|this\s+payee|that\s+payee|payee'?s?\s+account|same\s+recipient|this\s+recipient|"
                 r"to\s+(?:the\s+)?same\s+account|receiving\s+account|same\s+counterparty", low):
        return "payee"
    if re.search(r"same\s+customer|this\s+customer|the\s+customer|that\s+customer|\btheir\b|\bthey\b|\bthem\b", low):
        cust = True
    else:
        cust = False
    if re.search(r"same\s+account|this\s+account|that\s+account|the\s+account\b|from\s+(?:the|this)\s+account", low):
        return "account"
    return "customer" if cust else None


def _types(low):
    ts = set()
    if re.search(r"outgoing\s+payments?|payments?\s+out\b|outflows?|money\s+(?:going\s+)?out", low):
        ts |= {"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"}
    if re.search(r"\btransfers?\b", low):
        ts.add("TRANSFER")
    if re.search(r"cash-?\s?outs?|cashouts?", low):
        ts.add("MFS_CASHOUT")
    if re.search(r"card\s+(?:payments?|transactions?|txns?|purchases?)|card\s+was\s+used|payments?\s+(?:with|on)\s+(?:the|this|that)\s+card", low):
        ts.add("CARD_TXN")
    if re.search(r"bill\s+payments?|bills?\s+paid|paid\s+(?:a\s+)?bills?", low):
        ts.add("BILL_PAY")
    if re.search(r"\blog(?:-|\s)?ins?\b|\blogins?\b|\blogged\s+in\b|log\s+in\b|\blogging\s+in\b", low):
        ts.add("LOGIN")
    return ts


FAILED_RE = (r"fail|unsuccess|wrong\s+password|success\s+(?:equals|is|was|=)\s+false|did\s+not\s+(?:succeed|work)|"
             r"didn't\s+(?:succeed|work)|not\s+successful|could\s+not\s+log\s+in|couldn't\s+log\s+in")


def _since_word(low, hint):
    return (hint and hint.get("ago")) or bool(re.search(
        r"minutes?\s+(?:since|ago|have\s+passed|passed|had\s+passed|elapsed)|how\s+(?:many\s+minutes|long)\s+(?:ago|since)|"
        r"since\s+(?:the|their|this)|whole\s+minutes", low))


def _fact(subject, full_exp, full_low, ctx, hint=None):
    """Map a subject phrase to a keyword. Unknown concepts -> an undefined name (reads as missing)."""
    sl = re.sub(r"\s+", " ", subject.lower()).strip()
    s_all = sl
    hint = hint or {}

    # Explicitly undefined things
    if re.search(r"risk\s+score|credit\s+score|fraud\s+score|velocity\s+score|trust\s+score|\bscore\b", s_all):
        return "undefined.score"

    # ---------- boolean facts named by meaning
    if re.search(r"payee\s+(?:is|was)\s+(?:not\s+)?new|new\s+payee|never\s+paid|first\s+time\s+(?:paying|they\s+pay)|not\s+paid\s+(?:them\s+|this\s+payee\s+)?before|payee\s+(?:is|was)\s+a\s+new", s_all) \
            and not re.search(r"\bsum\b|\btotal\b|number\s+of|\bamounts\b", s_all):
        return "counterparty.is_new"
    if re.search(r"confirmed\s+(?:as\s+)?(?:an?\s+)?fraud|fraudster", s_all):
        return "counterparty.confirmed_fraud"
    if re.search(r"(?:place|geo|city|location|district|where\s+(?:this|the)\s+event)\b.*\b(?:is|was|matches|equals)\b.*\b(?:usual|home)\s+(?:city|district|geo|place|location|town)|"
                 r"same\s+as\s+(?:the\s+customer'?s?\s+|their\s+)?(?:usual|home)", s_all):
        return "txn.geo_is_home"
    if re.search(r"device\s+(?:that\s+)?(?:the\s+customer|they|the\s+account|it)\s+(?:moved|switched|changed)\s+(?:the\s+account\s+)?to", s_all):
        return "f.new_device"
    if re.search(r"(?:made|done|sent|happened|is|was)\s+(?:from|in|at)\s+(?:the\s+customer'?s?\s+|their\s+)?(?:own\s+)?(?:usual\s+)?home|geo\s+is\s+(?:the\s+)?(?:customer'?s?\s+)?home|\bat\s+home\b|\bfrom\s+home\b|geo_is_home", s_all):
        return "txn.geo_is_home"
    if re.search(r"login\s+(?:worked|succeeded|was\s+successful)|whether\s+the\s+login|the\s+login\s+(?:worked|succeeded)", s_all):
        return "event.success"

    # ---------- history features & minute counters
    types = _types(s_all)
    win = _window(s_all)
    key = _key(s_all)
    inc = _inc(s_all)
    since = _since_word(s_all, hint)

    # minutes since ... ("latest X is missing or null" also names the minutes-since fact)
    latest_word = bool(re.search(r"\blatest\b|\blast\b|\bmost\s+recent\b", s_all))
    other_latest = bool(re.search(r"\bmemo\b|\bnote\b|method|new\s+device|device\s+(?:after|from)|\bamount|largest|biggest|"
                                  r"highest|\bsum\b|\btotal\b|number\s+of|how\s+many|\bdays?\b", s_all))
    since = since or (latest_word and not other_latest and win is None)
    if since:
        if re.search(r"\bsim\b", s_all):
            return "f.mins_since_sim_swap"
        if re.search(r"device\s+change|changed\s+(?:their\s+|the\s+|a\s+)?device|moved\s+(?:the|their)\s+account|switched\s+device", s_all) and not re.search(r"\bnew\s+device\s+(?:id|of)\b", s_all):
            return "f.mins_since_device_change"
        if re.search(r"password|reset", s_all):
            return "f.mins_since_reset"
        if re.search(r"beneficiar", s_all):
            return "counterparty.mins_since_beneficiary_add"
        if "LOGIN" in types:
            if re.search(FAILED_RE, s_all):
                return "f.mins_since_fail"
            return "f.mins_since_login"
        if (types & {"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"}) and not win:
            if types == {"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"}:
                return "f.mins_since_out"
            return "undefined.mins_since_" + "_".join(sorted(types)).lower()

    # days since first paid
    if re.search(r"first\s+(?:paid|seen|payment)|first\s+sent", s_all) and (hint.get("days") or re.search(r"\bdays?\b", s_all)):
        return "counterparty.first_seen_days"

    # memo / method / new device of the latest earlier event
    if re.search(r"\bmemo\b|\bnote\b|\breference\s+text\b", s_all) and re.search(r"latest|last|previous|most\s+recent|earlier|prior", s_all):
        if types == {"TRANSFER"}:
            return "f.last_memo"
        if types == {"TRANSFER", "MFS_CASHOUT"}:
            return "f.last_out_memo"
        if "outgoing" in s_all:
            return "undefined.last_outgoing_memo"
        return "undefined.last_memo_" + "_".join(sorted(types)).lower()
    if re.search(r"method", s_all) and re.search(r"reset", s_all) and re.search(r"latest|last|previous|most\s+recent|earlier", s_all):
        return "f.last_reset_method"
    if (re.search(r"new\s+device", s_all) and re.search(r"latest|last|previous|most\s+recent|earlier", s_all) and
            re.search(r"device\s+change|changed|moved", s_all)) or \
            re.search(r"new\s+device\s+(?:from|of|in|after|set\s+by)\s+(?:that|the|this|their|its)\s+(?:latest\s+|last\s+|most\s+recent\s+)?(?:device\s+)?change", s_all):
        return "f.new_device"

    agg = None
    if re.search(r"number\s+of\s+(?:different|distinct|unique|separate)|how\s+many\s+(?:different|distinct|unique|separate)|"
                 r"different\s+(?:agents|accounts|senders|customers|people|devices|payers)|distinct|unique", s_all):
        agg = "distinct"
    elif re.search(r"\b(?:sum|total|combined|added\s+up|add\s+up|altogether|in\s+total)\b", s_all):
        agg = "sum"
    elif re.search(r"\b(?:largest|biggest|highest|maximum|max|single\s+largest)\b", s_all):
        agg = "max"
    elif re.search(r"\bnumber\s+of\b|\bhow\s+many\b|\bcount\b|\btimes\b|\bmade\b.*\b(?:payments?|transfers?|cash-?outs?|logins?)\b|"
                   r"\bsent\b|\bfailed\b|\bpayments?\b|\btransfers\b|\bcash-?outs\b|\blogins\b", s_all) and win:
        agg = "count"
    if (hint.get("times") or hint.get("bare")) and win and types:
        agg = agg or "count"

    if agg and win is not None:
        failed = bool(re.search(FAILED_RE, s_all))
        if "LOGIN" in types or re.search(r"failed\s+to\s+log|log\s+in", s_all):
            types = types | {"LOGIN"}
        name = _match_feature(agg, types, key, win, inc, s_all, failed)
        if name:
            return name

    # ---------- built-ins
    if re.search(r"percent|per\s+cent|%|percentage|divided\s+by|times\s+100|multiplied\s+by\s+100|\bratio\b", s_all) and re.search(r"month", s_all):
        return "txn.amount_pct_of_monthly_avg"
    if re.search(r"could\s+still\s+spend|available\s+balance|\bbalance\b|left\s+to\s+spend|can\s+still\s+spend", s_all):
        return "account.balance"
    if re.search(r"\bhour\b|o'clock|clock", s_all):
        return "txn.hour"
    if re.search(r"first\s+paid|first\s+seen|date\s+(?:this|the)\s+customer\s+first", s_all):
        return "event.counterparty.first_seen"

    # ---------- event fields
    if re.search(r"average\s+monthly|monthly\s+average|avg_monthly", s_all):
        return "event.customer.avg_monthly_out"
    if re.search(r"\bamount\b|\bsum\s+of\s+money\b|\bvalue\s+of\s+(?:the|this)\b|how\s+much", s_all):
        return "event.amount"
    if re.search(r"account\s+(?:was\s+)?opened|account\s+age|age\s+of\s+the\s+account|account\s+is\s+\w*\s*days?\s+old|days\s+old", s_all) or \
            (re.search(r"\baccount\b", s_all) and re.search(r"\bold\b", s_all) and (hint.get("days") or "day" in s_all)):
        return "event.customer.account_age_days"
    if re.search(r"last\s+active|inactive|dormant|since\s+(?:the\s+customer|they)\s+(?:was|were)\s+(?:last\s+)?active|days\s+since\s+(?:the\s+)?(?:customer'?s?\s+)?last\s+activity|last\s+activity", s_all):
        return "event.customer.last_active_days"
    if re.search(r"\bsegment\b", s_all):
        return "event.customer.segment"
    if re.search(r"age\s+band|\bage\b", s_all):
        return "event.customer.age_band"
    if re.search(r"home\s+(?:city|district|geo|town|location)|usual\s+(?:city|district|location|place)", s_all):
        return "event.customer.home_geo"
    if re.search(r"\brail\b", s_all):
        return "event.rail"
    if re.search(r"merchant", s_all):
        if re.search(r"country", s_all):
            return "event.merchant.country"
        if re.search(r"categor|sells|kind\s+of\s+(?:merchant|shop|business)|type\s+of\s+merchant", s_all):
            return "event.merchant.category"
        return "event.merchant.id"
    if re.search(r"entry\s+mode|how\s+the\s+card\s+was\s+used|card\s+was\s+used", s_all):
        return "event.entry_mode"
    if re.search(r"biller|kind\s+of\s+bill|type\s+of\s+bill|bill\s+categor|what\s+kind\s+of\s+bill", s_all):
        return "event.biller_category"
    if re.search(r"salary", s_all) and re.search(r"came\s+from|comes\s+from", s_all):
        return "event.source"
    if re.search(r"came\s+from|comes\s+from|country\s+of\s+origin|origin\s+country", s_all):
        return "event.source_country"
    if re.search(r"source\s+country|remittance\s+came\s+from|country\s+(?:the|this)\s+remittance|sending\s+country|where\s+the\s+remittance", s_all):
        return "event.source_country"
    if re.search(r"who\s+paid\s+the\s+salary|salary\s+source|source\s+of\s+the\s+salary|employer|\bsource\b|paid\s+the\s+salary", s_all):
        return "event.source"
    if re.search(r"old\s+device|previous\s+device|device\s+before", s_all):
        return "event.old_device_id"
    if re.search(r"new\s+device|device\s+after", s_all):
        return "event.new_device_id"
    if re.search(r"reset\s+method|method|how\s+(?:the\s+|their\s+|this\s+)?(?:password|it)\s+was\s+reset|"
                 r"\bway\s+(?:\w+\s+){0,3}(?:was|were|got|is)\s+reset", s_all):
        return "event.method"
    if re.search(r"beneficiar|saved\s+(?:as\s+(?:a|the)\s+)?payee|payee\s+(?:that\s+was\s+|who\s+was\s+)?(?:just\s+)?saved|"
                 r"account\s+(?:being\s+)?saved", s_all):
        if re.search(r"bank", s_all):
            return "event.beneficiary.bank"
        if re.search(r"name", s_all):
            return "event.beneficiary.name"
        return "event.beneficiary.account_id"
    if re.search(r"payee|counterparty|recipient", s_all):
        if re.search(r"bank", s_all):
            return "event.counterparty.bank"
        if re.search(r"name", s_all):
            return "event.counterparty.name"
        return "event.counterparty.account_id"
    if re.search(r"\bmemo\b|\bnote\b", s_all):
        return "event.memo"
    if re.search(r"\bagent\b", s_all):
        return "event.agent_id"
    if re.search(r"\bverdict\b", s_all):
        if re.search(r"seq|event\s+(?:the|this)\s+verdict\s+is\s+about|refer", s_all):
            return "event.ref_seq"
        return "event.verdict"
    if re.search(r"\bref(?:erenced)?[\s_]seq\b|earlier\s+event", s_all):
        return "event.ref_seq"
    if re.search(r"\bcard\b", s_all):
        return "event.card_id"
    if re.search(r"\bdevice\b", s_all):
        return "event.device_id"
    if re.search(r"login\s+(?:worked|succeeded|was\s+successful)|\bsuccess\b|succeeded|worked", s_all):
        return "event.success"
    if re.search(r"event\s+type|type\s+of\s+(?:the\s+)?event|kind\s+of\s+event|\bthe\s+event\s+is\b|\bit\s+is\s+an?\b|\bit's\s+an?\b", s_all):
        return "event.type"
    if re.search(r"\bcity\b|\bdistrict\b|\bgeo\b|where\s+(?:this|the)\s+(?:event|payment|transfer|cash-?out|login)|location|place", s_all):
        return "event.geo"
    if re.search(r"\bcustomer\b", s_all) and re.search(r"\bid\b|identifier|\bis\s*$|customer\s*$", s_all):
        return "event.customer.id"
    if re.search(r"\baccount\b", s_all):
        return "event.account_id"
    raise LeafError(f"unknown fact phrase {subject!r}")


def _match_feature(agg, types, key, win, inc, s_all, failed):
    out4 = {"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"}
    cands = []
    for name, sp in FEATURES.items():
        if sp["kind"] != agg:
            continue
        cands.append((name, sp))

    def pick(pred):
        return [n for n, sp in cands if pred(sp)]

    t = set(types)
    # distinct: what is being counted decides the field
    if agg == "distinct":
        if re.search(r"agents?", s_all):
            field = "agent_id"
        elif re.search(r"devices?", s_all) and key != "device":
            field = "device_id"
        elif re.search(r"customers?|people|persons|users", s_all):
            field = "customer.id"
        elif re.search(r"accounts?|senders?|payers?", s_all):
            field = "account_id"
        else:
            field = None
        names = pick(lambda sp: (field is None or sp["field"] == field) and sp["window"] == win and
                     (not t or set(sp["types"]) == t or set(sp["types"]) <= t | {"LOGIN"}))
        if key:
            names = [n for n in names if FEATURES[n]["key"] == key] or names
    else:
        filt = None
        if failed:
            filt = "failed"
        elif re.search(r"\b10000\b", s_all) and "device" in s_all:
            filt = "big10000"
        elif re.search(r"\b100\b", s_all) and "card" in s_all:
            filt = "small100"
        elif agg == "sum" and re.search(r"never\s+paid|new\s+payees?|first\s+time|not\s+paid\s+before|first_seen|"
                                        r"first[-\s]?seen.*(?:missing|null)", s_all):
            filt = "new_payee"
        names = pick(lambda sp: sp["window"] == win and sp["filt"] == filt and
                     (not t or set(sp["types"]) == t))
        if key:
            keyed = [n for n in names if FEATURES[n]["key"] == key]
            names = keyed if keyed else ([] if key in ("card", "device", "payee") else names)
        if not names and t:
            # undefined window or combination -> a name the table does not have (reads as missing)
            base = {"count": "count", "sum": "sum", "max": "max"}[agg]
            return f"undefined.{base}_{'_'.join(sorted(t)).lower()}_{key}_{win}m"
    if key is None and len(names) > 1:
        # a key nobody named is the customer's or the account's, never a card/device/payee
        names = [n for n in names if FEATURES[n]["key"] in ("customer", "account")] or names
    if inc is not None and len(names) > 1:
        names = [n for n in names if FEATURES[n]["inc"] == inc] or names
    if len(names) > 1:
        # prefer the one whose inc matches 'not said' -> not included
        exc = [n for n in names if not FEATURES[n]["inc"]]
        names = exc or names
    if inc is not None and len(names) == 1 and FEATURES[names[0]]["inc"] != inc:
        # e.g. "including this one" where the table only has an excluding feature
        return f"undefined.{names[0][2:]}_{'inc' if inc else 'exc'}"
    return names[0] if names else None


# --------------------------------------------------------------------------- entry
def parse_rule(text):
    problems = []
    ctx = Ctx()
    t = _normalize(text)
    ctx.raw = t
    t = _protect_quotes(t, ctx)
    t = _protect_parens(t, ctx)
    decision, reason, freeze, stop, cond_text, p1 = _extract_outcome(t)
    problems += p1
    cond_text = _clean_condition(cond_text)
    when = {"all": []}
    if not cond_text:
        problems.append("empty condition")
    else:
        prot = _protect(cond_text, ctx)
        toks = _merge_fragments(_tokenize(prot))
        try:
            parser = _P(toks, make_leaf_parser(ctx, problems))
            when = parser.seq(set())
            if parser.i < len(toks):
                problems.append(f"trailing tokens {toks[parser.i:]}")
        except ParseError as e:
            problems.append(f"structure: {e}")
            when = {"any": []}          # never true: an unread rule must not fire on everything
    rule = {"when": when, "then": {"decision": decision, "reason": reason, "freeze": freeze}, "stop": stop}
    confident = not problems
    return rule, confident, problems


def strip_private(cond):
    """Remove parser-only markers before the rule is used."""
    if isinstance(cond, dict):
        if "fact" in cond:
            return {"fact": cond["fact"], "op": cond["op"], "value": cond.get("value")}
        out = {}
        for k in ("all", "any"):
            if k in cond:
                out[k] = [strip_private(c) for c in cond[k]]
        if "not" in cond:
            out["not"] = strip_private(cond["not"])
        return out
    return cond

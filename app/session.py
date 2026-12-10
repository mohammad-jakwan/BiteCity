"""One simulated night: ordering, idempotency, ledger and the decision pipeline."""
import asyncio
import json
import logging
import time

from .compiler import start_compile
from .features import fact_value
from .keywords import MONEY_IN, MONEY_OUT
from .rules import graded_fact_names, run_rules
from .validation import canonical, parse_ts, sanitize

log = logging.getLogger("nightwatch")

ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}

# How long a money-out event may wait for a ruleset that is still being compiled.
RULESET_WAIT_S = 5.0


def _j(v):
    return json.dumps(v, ensure_ascii=False)


class Pending:
    __slots__ = ("canon", "ev", "future", "arrived")

    def __init__(self, canon, ev, future):
        self.canon = canon
        self.ev = ev
        self.future = future
        self.arrived = asyncio.get_running_loop().time()


class Session:
    def __init__(self, start_ev):
        cfg = start_ev["config"]
        self.sid = start_ev["session_id"]
        self.gap_s = max(cfg.get("gap_timeout_ms", 1500), 0) / 1000.0
        self.capacity = cfg["hold_capacity_per_hour"]
        self.accounts = {a["account_id"]: a for a in cfg["accounts"]}
        self.balances = {a["account_id"]: a["balance"] for a in cfg["accounts"]}
        self.frozen = set()
        self.holds = {}            # seq -> {"account","amount","internal_to","open"}
        self.hold_count = {}       # hour bucket -> final HOLDs taken in that hour
        self.confirmed_fraud = set()
        self.history = []          # processed records in seq order
        self.by_seq = {}           # seq -> processed record
        self.responses = {}        # seq -> (status, body, canon)
        self.pending = {}          # seq -> Pending (arrived, not processed yet)
        self.given_up = set()
        self.next_seq = start_ev["seq"] + 1
        self.lock = asyncio.Lock()
        self.gap_task = None
        self.gap_for = None
        self.ruleset = start_compile(cfg["rules"])
        self.last_touch = time.time()

    # ---------------------------------------------------------------- intake
    async def submit(self, ev):
        """Called for every valid, non-SESSION_START event of this night."""
        self.last_touch = time.time()
        seq = ev["seq"]
        canon = canonical(ev)
        done = self.responses.get(seq)
        if done is not None:
            status, body, c = done
            if c == canon:
                return status, body
            return 409, {"error": "PAYLOAD_MISMATCH"}
        if seq in self.given_up or seq < self.next_seq:
            return 409, {"error": "STALE_SEQ"}
        p = self.pending.get(seq)
        if p is not None:
            if p.canon != canon:
                return 409, {"error": "PAYLOAD_MISMATCH"}
            return await asyncio.shield(p.future)
        p = Pending(canon, sanitize(ev), asyncio.get_running_loop().create_future())
        self.pending[seq] = p
        asyncio.ensure_future(self.drain())
        return await asyncio.shield(p.future)

    async def drain(self):
        async with self.lock:
            while self.next_seq in self.pending:
                seq = self.next_seq
                p = self.pending[seq]
                try:
                    status, body = await self.process(p.ev)
                except Exception:  # never let one event kill the night
                    log.exception("process failed sid=%s seq=%s", self.sid, seq)
                    status, body = 200, dict(ACK)
                self.responses[seq] = (status, body, p.canon)
                del self.pending[seq]
                self.next_seq = seq + 1
                if not p.future.done():
                    p.future.set_result((status, body))
            self._arm_gap_timer()

    def _arm_gap_timer(self):
        if self.pending and self.next_seq not in self.pending:
            if self.gap_task is not None and not self.gap_task.done() and self.gap_for == self.next_seq:
                return  # already waiting for this seq
            if self.gap_task is not None and not self.gap_task.done():
                self.gap_task.cancel()
            # The gap is known since the oldest waiting event arrived: a second gap in the
            # same wave is given up right away instead of after another full timeout.
            loop = asyncio.get_running_loop()
            oldest = min(p.arrived for p in self.pending.values())
            delay = max(0.0, self.gap_s - (loop.time() - oldest))
            self.gap_for = self.next_seq
            self.gap_task = asyncio.ensure_future(self._gap_timer(self.next_seq, delay))
        elif self.gap_task is not None and not self.gap_task.done():
            self.gap_task.cancel()
            self.gap_task = None

    async def _gap_timer(self, waiting_for, delay):
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            return
        async with self.lock:
            if self.next_seq != waiting_for or waiting_for in self.pending or not self.pending:
                return
            lowest = min(self.pending)
            for k in range(self.next_seq, lowest):
                self.given_up.add(k)          # a late copy now gets STALE_SEQ
            self.next_seq = lowest
            self.gap_task = None
        asyncio.ensure_future(self.drain())

    # --------------------------------------------------------------- rules
    async def current_ruleset(self):
        holder = self.ruleset
        if holder.final.done():
            try:
                return holder.final.result()
            except Exception:
                return holder.provisional
        if getattr(holder, "timed_out", False):
            return holder.provisional      # never stack waits: one slow compile costs one wait
        try:
            return await asyncio.wait_for(asyncio.shield(holder.final), timeout=RULESET_WAIT_S)
        except Exception:
            holder.timed_out = True
            return holder.provisional

    # ------------------------------------------------------------ pipeline
    async def process(self, ev):
        t = ev["type"]
        seq = ev["seq"]
        secs, day = parse_ts(ev["ts"])
        rec = {"seq": seq, "type": t, "t": secs, "date": day, "ev": ev}

        if t in MONEY_OUT:
            status, body = await self._money_out(ev, rec)
        elif t in MONEY_IN:
            acc = ev["account_id"]
            self.balances[acc] += ev["amount"]
            body = {"decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [],
                    "actions": [], "balance_after": self.balances[acc], "facts": {},
                    "explanation": f"APPROVE: incoming {t} of {ev['amount']} credited to {acc}."}
            status = 200
        else:
            if t == "RULES_UPDATE":
                self.ruleset = start_compile(ev["rules"])
            elif t == "ANALYST_VERDICT":
                self._verdict(ev)
            status, body = 200, dict(ACK)

        self.history.append(rec)
        self.by_seq[seq] = rec
        return status, body

    def _verdict(self, ev):
        ref = ev["ref_seq"]
        h = self.holds.get(ref)
        if h is not None and h["open"]:
            if ev["verdict"] == "FRAUD":
                self.balances[h["account"]] += h["amount"]          # released
            elif h["internal_to"] is not None:
                self.balances[h["internal_to"]] += h["amount"]      # captured + credited
            h["open"] = False
        target = self.by_seq.get(ref)
        if ev["verdict"] == "FRAUD" and target is not None and target["type"] == "TRANSFER":
            self.confirmed_fraud.add(target["ev"]["counterparty"]["account_id"])

    async def _money_out(self, ev, rec):
        acc = ev["account_id"]
        amt = ev["amount"]
        if acc in self.frozen:
            return 200, self._system(ev, "ACCOUNT_FROZEN")
        if self.balances[acc] < amt:
            return 200, self._system(ev, "INSUFFICIENT_FUNDS")

        ruleset = await self.current_ruleset()
        cache = {}

        def get(name):
            if name not in cache:
                try:
                    cache[name] = fact_value(name, ev, rec["t"], rec["date"], self)
                except Exception:
                    log.exception("fact %s failed", name)
                    cache[name] = None
            return cache[name]

        if ruleset is None:
            decision, reasons, matched, freeze = "APPROVE", ["NONE"], [], False
            names = []
        else:
            decision, reasons, matched, freeze = run_rules(ruleset, get)
            names = graded_fact_names(ruleset)
        facts = {n: get(n) for n in names}   # computed before any money moves

        note = ""
        if decision == "HOLD":
            bucket = rec["t"] // 3600
            if self.hold_count.get(bucket, 0) >= self.capacity:
                decision, reasons = "APPROVE", ["HOLD_CAPACITY_EXCEEDED"]
                note = " Analyst capacity for this hour is used up, so it is approved."
            else:
                self.hold_count[bucket] = self.hold_count.get(bucket, 0) + 1

        actions = []
        if decision == "DECLINE" and freeze:
            actions = [{"type": "FREEZE", "account_id": acc}]
            self.frozen.add(acc)

        internal_to = None
        if ev["type"] == "TRANSFER" and ev.get("rail") == "INTERNAL":
            internal_to = ev["counterparty"]["account_id"]
        if decision == "APPROVE":
            self.balances[acc] -= amt
            if internal_to is not None:
                self.balances[internal_to] += amt
        elif decision == "HOLD":
            self.balances[acc] -= amt
            self.holds[ev["seq"]] = {"account": acc, "amount": amt,
                                     "internal_to": internal_to, "open": True}

        who = ", ".join(matched) if matched else "default"
        fact_txt = ", ".join(f"{k}={_j(v)}" for k, v in facts.items())
        expl = f"{decision} by {who} ({', '.join(reasons)}); facts: {fact_txt}.{note}"
        return 200, {"decision": decision, "reason_codes": reasons, "matched_rules": matched,
                     "actions": actions, "balance_after": self.balances[acc],
                     "facts": facts, "explanation": expl}

    def _system(self, ev, code):
        acc = ev["account_id"]
        why = "the account is frozen" if code == "ACCOUNT_FROZEN" else \
            f"available balance {self.balances[acc]} is lower than {ev['amount']}"
        return {"decision": "DECLINE", "reason_codes": [code], "matched_rules": [], "actions": [],
                "balance_after": self.balances[acc], "facts": {},
                "explanation": f"DECLINE ({code}): {why}."}

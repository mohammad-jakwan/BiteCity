# Night Watch — Byte City Mission 01 (RUET CSE Fest 2K27)

A real-time fraud rule engine for the Byte City Bank night. One HTTP service with two endpoints:

| Method | Path      | What it does |
|--------|-----------|--------------|
| GET    | `/health` | `{"status":"ok"}` |
| POST   | `/decide` | one event in, one decision out (Problem Statement §7–§8) |

## Try it

Live base URL: **https://night-watch-r1w9.onrender.com**

```bash
curl https://night-watch-r1w9.onrender.com/health
# {"status":"ok"}
```

A night starts with `SESSION_START` (seq 1, carrying the accounts and the English ruleset); every later event
of that night uses the same `session_id` and the next `seq`. Use your own `session_id` so your test night
doesn't mix with anyone else's.

```bash
URL=https://night-watch-r1w9.onrender.com/decide

# 1) start a night with one account and one rule written in English
curl -s -X POST $URL -H 'Content-Type: application/json' -d '{"session_id":"demo-1","seq":1,"type":"SESSION_START","ts":"2026-12-10T22:30:00+06:00","received_at":"2026-12-10T22:30:00+06:00","config":{"night_start":"2026-12-10T22:30:00+06:00","night_end":"2026-12-11T04:00:00+06:00","hold_capacity_per_hour":5,"gap_timeout_ms":1500,"accounts":[{"account_id":"A-1","customer_id":"C-1","balance":80000}],"rules":{"version":"R-1","default":{"decision":"APPROVE","reason":"NONE"},"rules":[{"id":"R1","priority":10,"enabled":true,"text":"If the amount is 50000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest."}]}}}'
# {"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}

# 2) a 60000 Taka transfer: the rule holds it and reserves the money
curl -s -X POST $URL -H 'Content-Type: application/json' -d '{"session_id":"demo-1","seq":2,"type":"TRANSFER","ts":"2026-12-10T22:40:00+06:00","received_at":"2026-12-10T22:40:01+06:00","customer":{"id":"C-1","segment":"SALARIED","age_band":"26-35","account_age_days":900,"last_active_days":1,"avg_monthly_out":30000,"home_geo":"Dhaka"},"account_id":"A-1","amount":60000,"rail":"NPSB","device_id":"D-1","geo":"Dhaka","counterparty":{"account_id":"X-9","bank":"Eastern Bank","name":"Rakib","first_seen":null}}'
# {"decision":"HOLD","reason_codes":["MULE_ACTIVITY"],"matched_rules":["R1"],"actions":[],"balance_after":20000,...}
```

**Windows PowerShell** (its `curl` is a different command, so use `Invoke-RestMethod`):

```powershell
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$URL = "https://night-watch-r1w9.onrender.com/decide"
$start = '{"session_id":"demo-1","seq":1,"type":"SESSION_START","ts":"2026-12-10T22:30:00+06:00","received_at":"2026-12-10T22:30:00+06:00","config":{"night_start":"2026-12-10T22:30:00+06:00","night_end":"2026-12-11T04:00:00+06:00","hold_capacity_per_hour":5,"gap_timeout_ms":1500,"accounts":[{"account_id":"A-1","customer_id":"C-1","balance":80000}],"rules":{"version":"R-1","default":{"decision":"APPROVE","reason":"NONE"},"rules":[{"id":"R1","priority":10,"enabled":true,"text":"If the amount is 50000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest."}]}}}'
Invoke-RestMethod -Method Post -Uri $URL -ContentType "application/json" -Body $start
$tr = '{"session_id":"demo-1","seq":2,"type":"TRANSFER","ts":"2026-12-10T22:40:00+06:00","received_at":"2026-12-10T22:40:01+06:00","customer":{"id":"C-1","segment":"SALARIED","age_band":"26-35","account_age_days":900,"last_active_days":1,"avg_monthly_out":30000,"home_geo":"Dhaka"},"account_id":"A-1","amount":60000,"rail":"NPSB","device_id":"D-1","geo":"Dhaka","counterparty":{"account_id":"X-9","bank":"Eastern Bank","name":"Rakib","first_seen":null}}'
Invoke-RestMethod -Method Post -Uri $URL -ContentType "application/json" -Body $tr
```

Re-sending the same event returns the same stored answer. Change `session_id` (for example `demo-yourname`)
to start a fresh night, or edit a field and keep the id to see `409 PAYLOAD_MISMATCH`.

**Replay the whole practice night** (Mac, Linux or Windows, Python 3.10+ with `pip install httpx`):
`python tests/replay.py https://night-watch-r1w9.onrender.com tests/Night_Watch_Night_0.json`

**See an English rule turned into an exact rule** (from the repo folder, no install needed):

```bash
python -c "from app.parser import parse_rule; import json; print(json.dumps(parse_rule('If the amount is 50000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest.')[0], indent=2))"
```

## How it works

```
POST /decide
   │
   ├─ validation.py   400 errors (MALFORMED_JSON, MISSING_FIELD, INVALID_FIELD, UNKNOWN_TYPE, ...)
   ├─ main.py         UNKNOWN_SESSION / UNKNOWN_ACCOUNT, routes to the night's Session
   └─ session.py      per-night state
        ├─ ordering     events wait in a buffer until every earlier seq is done;
        │               a missing seq is given up after gap_timeout_ms (late copy → 409 STALE_SEQ)
        ├─ idempotency  duplicate seq → the stored answer; different payload → 409 PAYLOAD_MISMATCH
        ├─ ledger       balances, holds (reserve / release / capture), freezes, INTERNAL credits
        └─ pipeline     money in → frozen → funds → rule engine → hold capacity → freeze → apply
compiler.py   ruleset English → compiled rules (cached by text)
   ├─ parser.py   deterministic translator for the desk's conventions (Rule Language §1.7)
   └─ llm.py      Gemini fallback, only for a rule the parser is unsure about
rules.py      evaluates conditions (strict types, missing → false, NFC + lower-case contains_any)
features.py   built-in facts and all f.* history features (generic: kind / types / key / window)
keywords.py   the keyword table as data
```

Design decisions
- **One process, in-memory state.** Every night is isolated by `session_id`. Run with exactly one worker.
- **Strict seq order.** Events of a night are applied one at a time in seq order, so a rush of 30
  concurrent requests for the same account can never overspend.
- **Always ACK rulesets.** A 422 is never the expected answer, so the service always ACKs
  `SESSION_START` / `RULES_UPDATE` and uses its best translation.
- **Multiple matching rules (per the organizers' clarification).** Rules run by priority (ties by id)
  until a matching stop rule. The strictest matched decision wins: **DECLINE > HOLD > APPROVE**.
  `reason_codes` come only from the matched rules whose decision is that winning decision, in
  evaluation order, each once, with NONE only when there is nothing else to report (`rules.py: run_rules`).
- **Duplicates** are compared on everything except `received_at`, which the network may change.

## Run locally

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1      # terminal 1: the server
python tests/replay.py http://localhost:8000 tests/Night_Watch_Night_0.json   # terminal 2
```

## Tests

The parser tests run on their own. The server tests take a **base URL**: use `http://localhost:8000`
for a local run, or the live service `https://night-watch-r1w9.onrender.com`.

```bash
python tests/test_parser.py                      # 61 paraphrases of the desk's rules
python tests/test_parser_batch2.py               # 39 harder paraphrases
python tests/test_parser_batch3.py               # 22 more (outcome-first, nesting, not)
python tests/test_parser_batch4.py               # 92: every keyword, desk-style
python tests/test_parser_batch5.py               # 39: table wording, group headers, edge forms
python tests/test_parser_blind.py                # 120 written blind from the spec by a separate AI checker

BASE=https://night-watch-r1w9.onrender.com       # or http://localhost:8000
python tests/replay.py      $BASE tests/Night_Watch_Night_0.json   # practice night: 7/7
python tests/test_engine.py $BASE   # validation, ordering, ledger, features
python tests/load_test.py   $BASE   # 6 nights at once, 30-request rushes + duplicates
```

## Deploy

### How the live service runs (Render)
The live API at https://night-watch-r1w9.onrender.com is a Render **web service** built from this repo's
`Dockerfile`: one instance, one worker (state is in memory), region Singapore, health check path
`/health`, environment variables `GEMINI_API_KEY` (secret) and `GEMINI_MODEL`. A cron-job.org job calls
`/health` every 5 minutes so the instance stays awake. Auto-deploy is turned off after the final deploy,
so the service stays unchanged during evaluation.

### Alternative: any Ubuntu VM
```bash
git clone <this repo> night-watch && cd night-watch
sudo bash deploy/setup.sh          # installs the service (systemd) + Caddy HTTPS
echo 'GEMINI_API_KEY=your-key' | sudo tee .env && sudo systemctl restart nightwatch   # optional fallback
```
The script prints the public base URL (`https://<ip>.sslip.io`). On other hosts (Railway, Koyeb, Fly) use
the `Dockerfile` or `Procfile`, and keep one instance with no autoscaling and no sleeping.

## Tech stack
Python 3.12, FastAPI, Uvicorn (single worker, asyncio), httpx; Docker; hosted on Render (HTTPS by Render);
Google Gemini API as the rule-translation fallback. Optional VM path: Caddy (HTTPS) and systemd.

## AI tools used
- **Claude (Anthropic)** — AI coding assistant used while writing this code (allowed by rule 4.1).
- **Google Gemini API** (`gemini-4-hydrogen`, set by `GEMINI_MODEL`; if busy or unavailable it tries
  `gemini-flash-latest`, then `gemini-2.5-flash`): runtime fallback that translates a rule text the
  deterministic parser is not confident about.

## Credits
- **Open-source libraries:** [FastAPI](https://fastapi.tiangolo.com), [Uvicorn](https://www.uvicorn.org) and [httpx](https://www.python-httpx.org) (Python); the official Docker image `python:3.12-slim`; [Caddy](https://caddyserver.com) (only in the optional VM script `deploy/setup.sh`).
- **APIs:** Google Gemini API, used at runtime only as the fallback rule translator (see "AI tools used").
- **Services:** [Render](https://render.com) (hosting), [cron-job.org](https://cron-job.org) (keep-alive ping on `/health`), GitHub.
- **AI coding assistant:** Claude (Anthropic), listed under "AI tools used".
- **Problem:** Night Watch, Byte City AI Hackathon, Department of CSE, RUET. `tests/Night_Watch_Night_0.json` is the organizers' practice night, used only for testing.

All code in this repository was written during the round on 10 December 2026.

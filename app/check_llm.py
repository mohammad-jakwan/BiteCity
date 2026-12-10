"""Check that the Gemini fallback works on this machine.

    set -a; . ./.env; set +a; .venv/bin/python -m app.check_llm
"""
import asyncio
import json
import os

from . import llm

TEXT = ("If it's a card payment made online and the merchant's country is none of these: \"BD\", "
        "hold it for the analysts as card testing and keep checking the rest.")


async def main():
    if not llm.enabled():
        print("GEMINI_API_KEY is not set (the parser still works; the fallback is just off).")
        return
    print("model:", os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"))
    res = await llm.translate(TEXT)
    print("OK" if res else "FAILED (see warnings above)")
    if res:
        print(json.dumps(res, indent=1))


if __name__ == "__main__":
    asyncio.run(main())

"""Create the "demo" API key. Run from backend/: python -m scripts.seed [--rotate]."""

import argparse
import asyncio
import sys

from sqlalchemy.exc import InterfaceError, OperationalError

from app.config import get_settings
from app.db.session import SessionLocal, engine
from app.services.seed import SeedResult, seed_demo_key

BASE_URL = "http://localhost:8000/v1"
UNREACHABLE_MESSAGE = "Database not reachable — is it running? try: make up"
ADMIN_REMINDER = "Admin token: see ADMIN_TOKEN in .env"
EXAMPLES = """
API key (shown only once): {key}

Try it with curl:

curl {base_url}/chat/completions \\
  -H "Authorization: Bearer {key}" \\
  -H "Content-Type: application/json" \\
  -d '{{"model": "fast-chat", "messages": [{{"role": "user", "content": "Hello!"}}]}}'

Or with the openai Python SDK:

from openai import OpenAI
client = OpenAI(base_url="{base_url}", api_key="{key}")
messages = [{{"role": "user", "content": "Hello!"}}]
reply = client.chat.completions.create(model="fast-chat", messages=messages)
print(reply.choices[0].message.content)
"""


async def _seed(pepper: str, rotate: bool) -> SeedResult:
    try:
        async with SessionLocal() as session:
            return await seed_demo_key(session, pepper, rotate)
    finally:
        await engine.dispose()


def _print_result(result: SeedResult) -> None:
    print(result.message)
    if result.plain_key is not None:
        print(EXAMPLES.format(key=result.plain_key, base_url=BASE_URL))
    print(ADMIN_REMINDER)


def main(argv: list[str] | None = None) -> None:
    """Parse the arguments, seed the demo key and print how to use it."""
    parser = argparse.ArgumentParser(prog="python -m scripts.seed", description=__doc__)
    parser.add_argument("--rotate", action="store_true", help="revoke and replace the demo key")
    args = parser.parse_args(argv)
    pepper = get_settings().key_pepper.get_secret_value()
    if not pepper:
        sys.exit("KEY_PEPPER is not set; run: make setup")
    try:
        result = asyncio.run(_seed(pepper, args.rotate))
    except (OSError, InterfaceError, OperationalError):
        # Refused, unknown host, timeout (OSError) or rejected login (SQLAlchemy errors).
        print(UNREACHABLE_MESSAGE, file=sys.stderr)
        sys.exit(1)
    _print_result(result)


if __name__ == "__main__":
    main()

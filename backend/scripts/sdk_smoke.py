"""Live SDK check against a running gateway. Run from backend/: python -m scripts.sdk_smoke.

Reads GATEWAY_URL (default http://localhost:8000/v1) and GATEWAY_KEY from the environment.
It makes real (billed) upstream calls, so it is never part of the test suite.
"""

import os
import sys
from collections.abc import Callable

from openai import NotFoundError, OpenAI
from openai.types.chat import ChatCompletionMessageParam

DEFAULT_URL = "http://localhost:8000/v1"
ALIAS = "fast-chat"
UNKNOWN_MODEL = "no-such-model"
MESSAGES: list[ChatCompletionMessageParam] = [
    {"role": "user", "content": "Count from 1 to 5, digits only."}
]
MISSING_KEY_MESSAGE = (
    "GATEWAY_KEY is not set. Run `source scripts/dev-env.sh` and then `make sdk-smoke`, "
    "or `make sdk-smoke KEY=<gateway key>`."
)


def check_models(client: OpenAI) -> str:
    ids = [model.id for model in client.models.list().data]
    if ALIAS not in ids:
        raise AssertionError(f"{ALIAS} is not listed, got {ids}")
    return ", ".join(ids)


def check_chat(client: OpenAI) -> str:
    completion = client.chat.completions.create(model=ALIAS, messages=MESSAGES)
    content = completion.choices[0].message.content
    if not content:
        raise AssertionError("the reply has no content")
    return repr(content)


def check_stream(client: OpenAI) -> str:
    stream = client.chat.completions.create(
        model=ALIAS, messages=MESSAGES, stream=True, stream_options={"include_usage": True}
    )
    tokens = 0
    usage = None
    for chunk in stream:
        usage = chunk.usage or usage
        for choice in chunk.choices:
            if choice.delta.content:
                tokens += 1
                print(choice.delta.content, end="", flush=True)
    print(flush=True)
    if not tokens or usage is None:
        raise AssertionError(f"got {tokens} content chunks, usage={usage}")
    return f"{usage.prompt_tokens} prompt + {usage.completion_tokens} completion tokens"


def check_unknown_model(client: OpenAI) -> str:
    try:
        client.chat.completions.create(model=UNKNOWN_MODEL, messages=MESSAGES)
    except NotFoundError as err:
        return f"NotFoundError, code={err.code}"
    raise AssertionError(f"{UNKNOWN_MODEL} was accepted")


CHECKS: list[tuple[str, Callable[[OpenAI], str]]] = [
    ("models.list", check_models),
    ("chat", check_chat),
    ("chat stream", check_stream),
    ("unknown model", check_unknown_model),
]


def run_check(name: str, check: Callable[[OpenAI], str], client: OpenAI) -> bool:
    """Run one check and print its PASS/FAIL line."""
    try:
        detail = check(client)
    except Exception as err:  # any failure is a FAIL line; the other checks still run
        print(f"FAIL {name}: {type(err).__name__}: {err}", flush=True)
        return False
    print(f"PASS {name}: {detail}", flush=True)
    return True


def main() -> None:
    """Run every check; exit 1 if the key is missing or any check fails."""
    api_key = os.environ.get("GATEWAY_KEY")
    if not api_key:
        sys.exit(MISSING_KEY_MESSAGE)
    base_url = os.environ.get("GATEWAY_URL") or DEFAULT_URL
    with OpenAI(base_url=base_url, api_key=api_key) as client:
        results = [run_check(name, check, client) for name, check in CHECKS]
    if not all(results):
        sys.exit(1)


if __name__ == "__main__":
    main()
